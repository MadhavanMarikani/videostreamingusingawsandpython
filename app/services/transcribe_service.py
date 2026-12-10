"""Amazon Transcribe (Speech-to-Text) integration for automatic subtitles."""

import json
from pathlib import Path
from typing import Any, Dict, Optional
import uuid

import boto3

from app.core.config import Settings, get_settings
from app.core.logging import get_logger, log_event
from app.services.s3_service import S3Service

logger = get_logger(__name__)

TRANSCRIBE_SUPPORTED_EXTENSIONS = {".mp4", ".mp3", ".wav", ".flac", ".ogg", ".webm", ".amr", ".m4a"}


class TranscribeService:
    """Manages Amazon Transcribe STT jobs for uploaded videos."""

    def __init__(self, settings: Optional[Settings] = None, s3_service: Optional[S3Service] = None):
        self.settings = settings or get_settings()
        self.s3 = s3_service or S3Service(self.settings)
        self.mock_mode = self.settings.aws_mock_mode
        self._client = None

    def _get_client(self):
        if self._client is None:
            self._client = boto3.client("transcribe", region_name=self.settings.aws_region)
        return self._client

    @staticmethod
    def media_format_for_key(s3_key: str) -> str:
        ext = Path(s3_key).suffix.lower().lstrip(".")
        if ext in ("mp4", "m4a", "mov"):
            return "mp4"
        if ext in ("mp3", "wav", "flac", "ogg", "webm", "amr"):
            return ext
        return "mp4"

    def start_transcription(
        self,
        video_id: str,
        input_s3_key: str,
        language_code: str,
        duration_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Start an Amazon Transcribe job (or write mock Transcribe JSON in AWS_MOCK_MODE)."""
        job_name = f"mbs-{video_id}-{uuid.uuid4().hex[:8]}"
        output_key = self.s3.build_transcription_key(video_id)

        if self.mock_mode:
            mock_payload = self._build_mock_transcribe_json(job_name, duration_sec or 10.0)
            self.s3.put_bytes(
                output_key,
                json.dumps(mock_payload).encode("utf-8"),
                content_type="application/json",
            )
            log_event(
                logger,
                20,
                "transcribe_mock_job_completed",
                video_id=video_id,
                job_name=job_name,
                language=language_code,
            )
            return {
                "job_name": job_name,
                "status": "COMPLETED",
                "transcription_s3_key": output_key,
            }

        client = self._get_client()
        media_uri = f"s3://{self.settings.s3_bucket_name}/{input_s3_key}"
        media_format = self.media_format_for_key(input_s3_key)

        client.start_transcription_job(
            TranscriptionJobName=job_name,
            LanguageCode=language_code,
            MediaFormat=media_format,
            Media={"MediaFileUri": media_uri},
            OutputBucketName=self.settings.transcribe_output_bucket,
            OutputKey=output_key,
        )
        log_event(
            logger,
            20,
            "transcribe_job_started",
            video_id=video_id,
            job_name=job_name,
            language=language_code,
        )
        return {
            "job_name": job_name,
            "status": "IN_PROGRESS",
            "transcription_s3_key": output_key,
        }

    def get_job_status(self, job_name: str) -> Dict[str, Any]:
        """Query Amazon Transcribe job status."""
        if self.mock_mode and job_name.startswith("mbs-"):
            return {"job_name": job_name, "status": "COMPLETED", "failure_reason": None}

        client = self._get_client()
        resp = client.get_transcription_job(TranscriptionJobName=job_name)
        job = resp["TranscriptionJob"]
        return {
            "job_name": job["TranscriptionJobName"],
            "status": job["TranscriptionJobStatus"],
            "failure_reason": job.get("FailureReason"),
            "transcript_uri": job.get("Transcript", {}).get("TranscriptFileUri"),
        }

    @staticmethod
    def _build_mock_transcribe_json(job_name: str, duration_sec: float) -> Dict[str, Any]:
        """Generate realistic Amazon Transcribe JSON output for local dev/testing."""
        items = [
            {"start_time": "0.50", "end_time": "0.90", "alternatives": [{"confidence": "0.99", "content": "Hello"}], "type": "pronunciation"},
            {"alternatives": [{"confidence": "0.0", "content": ","}], "type": "punctuation"},
            {"start_time": "1.00", "end_time": "1.50", "alternatives": [{"confidence": "0.99", "content": "welcome"}], "type": "pronunciation"},
            {"start_time": "1.55", "end_time": "2.10", "alternatives": [{"confidence": "0.98", "content": "everyone"}], "type": "pronunciation"},
            {"alternatives": [{"confidence": "0.0", "content": "."}], "type": "punctuation"},
        ]
        if duration_sec >= 4.0:
            items.extend([
                {"start_time": "2.50", "end_time": "2.90", "alternatives": [{"confidence": "0.99", "content": "Today"}], "type": "pronunciation"},
                {"start_time": "2.95", "end_time": "3.15", "alternatives": [{"confidence": "0.99", "content": "we"}], "type": "pronunciation"},
                {"start_time": "3.20", "end_time": "3.45", "alternatives": [{"confidence": "0.99", "content": "are"}], "type": "pronunciation"},
                {"start_time": "3.50", "end_time": "4.00", "alternatives": [{"confidence": "0.99", "content": "streaming"}], "type": "pronunciation"},
                {"start_time": "4.05", "end_time": "4.50", "alternatives": [{"confidence": "0.99", "content": "HLS"}], "type": "pronunciation"},
                {"alternatives": [{"confidence": "0.0", "content": "."}], "type": "punctuation"},
            ])
        return {
            "jobName": job_name,
            "status": "COMPLETED",
            "results": {
                "transcripts": [{"transcript": "Hello, welcome everyone. Today we are streaming HLS."}],
                "items": items,
            },
        }
