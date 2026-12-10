"""Processing orchestration service coordinating MediaConvert, Transcribe, and WebVTT."""

from datetime import datetime, timezone
import json
import time
from typing import Any, Dict, Optional

import boto3
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger, log_event
from app.models.processing_job import BranchStatus, VideoProcessingJob
from app.models.subtitle import VideoSubtitle
from app.models.video import ProcessingStatus, Video
from app.services.mediaconvert_service import MediaConvertService
from app.services.s3_service import S3Service
from app.services.subtitle_service import SubtitleService
from app.services.transcribe_service import TranscribeService

logger = get_logger(__name__)

ACTIVE_OR_DONE_STATES = {
    ProcessingStatus.QUEUED.value,
    ProcessingStatus.TRANSCODING.value,
    ProcessingStatus.TRANSCRIBING.value,
    ProcessingStatus.GENERATING_SUBTITLES.value,
    ProcessingStatus.FINALIZING.value,
    ProcessingStatus.READY.value,
}


class ProcessingService:
    """Idempotent state machine and coordinator for video + subtitle pipelines."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        s3_service: Optional[S3Service] = None,
        mediaconvert_service: Optional[MediaConvertService] = None,
        transcribe_service: Optional[TranscribeService] = None,
        subtitle_service: Optional[SubtitleService] = None,
    ):
        self.settings = settings or get_settings()
        self.s3 = s3_service or S3Service(self.settings)
        self.mediaconvert = mediaconvert_service or MediaConvertService(self.settings, self.s3)
        self.transcribe = transcribe_service or TranscribeService(self.settings, self.s3)
        self.subtitles = subtitle_service or SubtitleService(self.settings, self.s3)

    def enqueue_or_start(self, db: Session, video: Video, force: bool = False) -> VideoProcessingJob:
        """Start or enqueue processing idempotently. Duplicate calls are no-ops."""
        job = db.query(VideoProcessingJob).filter(VideoProcessingJob.video_id == video.id).first()
        if not force and video.processing_status in ACTIVE_OR_DONE_STATES and job is not None:
            log_event(
                logger,
                20,
                "processing_duplicate_ignored",
                video_id=video.id,
                status=video.processing_status,
            )
            return job

        if job is None:
            job = VideoProcessingJob(video_id=video.id)
            db.add(job)

        video.processing_status = ProcessingStatus.QUEUED.value
        job.started_at = datetime.now(timezone.utc)
        job.completed_at = None
        job.error_message = None
        if force:
            job.video_status = BranchStatus.PENDING.value
            job.subtitle_status = BranchStatus.PENDING.value
        db.commit()
        db.refresh(job)

        # In real AWS mode with Step Functions or SQS configured, dispatch asynchronously
        if not self.settings.aws_mock_mode:
            if self.settings.step_functions_state_machine_arn:
                sfn = boto3.client("stepfunctions", region_name=self.settings.aws_region)
                resp = sfn.start_execution(
                    stateMachineArn=self.settings.step_functions_state_machine_arn,
                    name=f"mbs-{video.id}-r{job.retry_count}-{int(time.time())}",
                    input=json.dumps({
                        "video_id": video.id,
                        "original_s3_key": video.original_s3_key,
                        "source_language": video.source_language,
                        "source_width": video.source_width,
                        "source_height": video.source_height,
                        "duration": video.duration,
                    }),
                )
                job.step_function_execution_arn = resp["executionArn"]
                db.commit()
                return job

            if self.settings.sqs_processing_queue_url:
                sqs = boto3.client("sqs", region_name=self.settings.aws_region)
                sqs.send_message(
                    QueueUrl=self.settings.sqs_processing_queue_url,
                    MessageBody=json.dumps({"video_id": video.id}),
                )
                return job

        # Direct execution (local mock mode or direct backend orchestration)
        return self.execute_pipeline(db, video, job)

    def execute_pipeline(self, db: Session, video: Video, job: VideoProcessingJob) -> VideoProcessingJob:
        """Run MediaConvert and Transcribe branches and finalize when both complete."""
        try:
            # Branch A: AWS Elemental MediaConvert
            if job.video_status != BranchStatus.COMPLETED.value:
                video.processing_status = ProcessingStatus.TRANSCODING.value
                job.video_status = BranchStatus.IN_PROGRESS.value
                db.commit()

                t0 = time.perf_counter()
                mc_res = self.mediaconvert.create_hls_job(
                    video_id=video.id,
                    input_s3_key=video.original_s3_key,
                    source_width=video.source_width,
                    source_height=video.source_height,
                    duration_sec=video.duration,
                )
                job.mediaconvert_job_id = mc_res["job_id"]
                video.hls_s3_prefix = mc_res["hls_prefix"]
                video.thumbnail_s3_key = mc_res["thumbnail_key"]
                video.cloudfront_path = f"/{mc_res['hls_prefix']}master.m3u8"

                if mc_res["status"] == "COMPLETE":
                    job.video_status = BranchStatus.COMPLETED.value
                    job.mediaconvert_duration_sec = round(time.perf_counter() - t0, 3)
                db.commit()

            # Branch B: Amazon Transcribe + WebVTT
            if job.subtitle_status != BranchStatus.COMPLETED.value:
                video.processing_status = ProcessingStatus.TRANSCRIBING.value
                job.subtitle_status = BranchStatus.IN_PROGRESS.value
                db.commit()

                t1 = time.perf_counter()
                tr_res = self.transcribe.start_transcription(
                    video_id=video.id,
                    input_s3_key=video.original_s3_key,
                    language_code=video.source_language,
                    duration_sec=video.duration,
                )
                job.transcribe_job_name = tr_res["job_name"]
                db.commit()

                if tr_res["status"] == "COMPLETED":
                    job.transcribe_duration_sec = round(time.perf_counter() - t1, 3)
                    self.complete_subtitle_generation(
                        db=db,
                        video=video,
                        job=job,
                        transcription_s3_key=tr_res["transcription_s3_key"],
                    )

            self.try_finalize_video(db, video.id)
            db.refresh(job)
            return job
        except Exception as exc:
            logger.exception("Processing pipeline failed for video_id=%s", video.id)
            job.error_message = str(exc)
            if job.video_status != BranchStatus.COMPLETED.value:
                job.video_status = BranchStatus.FAILED.value
            if job.subtitle_status != BranchStatus.COMPLETED.value:
                job.subtitle_status = BranchStatus.FAILED.value
            video.processing_status = ProcessingStatus.FAILED.value
            db.commit()
            return job

    def complete_subtitle_generation(
        self,
        db: Session,
        video: Video,
        job: VideoProcessingJob,
        transcription_s3_key: str,
    ) -> VideoSubtitle:
        """Convert Transcribe JSON into WebVTT and record VideoSubtitle row."""
        video.processing_status = ProcessingStatus.GENERATING_SUBTITLES.value
        db.commit()

        t0 = time.perf_counter()
        vtt_key = self.subtitles.generate_vtt_from_transcribe_s3(
            video_id=video.id,
            language=video.source_language,
            transcription_s3_key=transcription_s3_key,
        )
        job.subtitle_gen_duration_sec = round(time.perf_counter() - t0, 3)

        sub = (
            db.query(VideoSubtitle)
            .filter(VideoSubtitle.video_id == video.id, VideoSubtitle.language == video.source_language)
            .first()
        )
        if sub is None:
            sub = VideoSubtitle(
                video_id=video.id,
                language=video.source_language,
                subtitle_s3_key=vtt_key,
                format="vtt",
                status="READY",
            )
            db.add(sub)
        else:
            sub.subtitle_s3_key = vtt_key
            sub.status = "READY"

        job.subtitle_status = BranchStatus.COMPLETED.value
        db.commit()
        db.refresh(sub)
        return sub

    def handle_mediaconvert_event(
        self,
        db: Session,
        video_id: str,
        job_id: str,
        mc_status: str,
        error_message: Optional[str] = None,
    ) -> Optional[Video]:
        """Idempotent handler for EventBridge MediaConvert state change events."""
        video = db.query(Video).filter(Video.id == video_id).first()
        job = db.query(VideoProcessingJob).filter(VideoProcessingJob.video_id == video_id).first()
        if not video or not job:
            return None

        if job.mediaconvert_job_id and job.mediaconvert_job_id != job_id:
            log_event(logger, 30, "stale_mediaconvert_event_ignored", video_id=video_id, job_id=job_id)
            return video

        if mc_status == "COMPLETE":
            if job.video_status == BranchStatus.COMPLETED.value:
                return video
            job.video_status = BranchStatus.COMPLETED.value
            db.commit()
            self.try_finalize_video(db, video_id)
        elif mc_status == "ERROR":
            job.video_status = BranchStatus.FAILED.value
            job.error_message = error_message or "MediaConvert job failed"
            video.processing_status = ProcessingStatus.FAILED.value
            db.commit()
        return video

    def try_finalize_video(self, db: Session, video_id: str) -> bool:
        """Mark video READY only when BOTH video and subtitle branches are COMPLETED and outputs exist."""
        video = db.query(Video).filter(Video.id == video_id).first()
        job = db.query(VideoProcessingJob).filter(VideoProcessingJob.video_id == video_id).first()
        if not video or not job:
            return False

        if job.video_status != BranchStatus.COMPLETED.value or job.subtitle_status != BranchStatus.COMPLETED.value:
            return False

        video.processing_status = ProcessingStatus.FINALIZING.value
        db.commit()

        # Verify required S3 outputs exist
        hls_master_key = f"{self.s3.build_hls_prefix(video.id)}master.m3u8"
        sub_key = self.s3.build_subtitle_key(video.id, video.source_language)
        if not self.s3.object_exists(hls_master_key) or not self.s3.object_exists(sub_key):
            job.error_message = "Finalization failed: required HLS or WebVTT outputs missing in S3."
            video.processing_status = ProcessingStatus.FAILED.value
            db.commit()
            return False

        job.output_storage_bytes = self.s3.total_prefix_size(f"{self.settings.s3_original_prefix}/{video.id}/hls/")
        job.completed_at = datetime.now(timezone.utc)
        video.processing_status = ProcessingStatus.READY.value
        db.commit()
        log_event(logger, 20, "video_processing_ready", video_id=video.id)
        return True

    def retry_processing(self, db: Session, video: Video) -> VideoProcessingJob:
        """Retry a failed video processing job."""
        job = db.query(VideoProcessingJob).filter(VideoProcessingJob.video_id == video.id).first()
        if job is None:
            job = VideoProcessingJob(video_id=video.id)
            db.add(job)
        job.retry_count += 1
        job.error_message = None
        if job.video_status == BranchStatus.FAILED.value:
            job.video_status = BranchStatus.PENDING.value
        if job.subtitle_status == BranchStatus.FAILED.value:
            job.subtitle_status = BranchStatus.PENDING.value
        db.commit()
        return self.enqueue_or_start(db, video, force=True)
