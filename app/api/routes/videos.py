"""Video upload, listing, status, and processing retry routes."""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser, require_admin
from app.database.connection import get_db
from app.models.processing_job import VideoProcessingJob
from app.models.video import ProcessingStatus, Video
from app.schemas.subtitle import SubtitleTrackResponse
from app.schemas.video import (
    ConfirmUploadRequest,
    ProcessingStatusResponse,
    UploadUrlRequest,
    UploadUrlResponse,
    VideoListResponse,
    VideoResponse,
)
from app.services.cloudfront_service import CloudFrontService
from app.services.processing_service import ProcessingService
from app.services.s3_service import S3Service
from app.utils.validators import validate_upload_request

router = APIRouter(prefix="/videos", tags=["videos"])


def _to_video_response(video: Video, cf: CloudFrontService) -> VideoResponse:
    job_resp = None
    if video.processing_jobs:
        j = video.processing_jobs[0]
        job_resp = ProcessingStatusResponse(
            video_id=video.id,
            processing_status=video.processing_status,
            video_status=j.video_status,
            subtitle_status=j.subtitle_status,
            mediaconvert_job_id=j.mediaconvert_job_id,
            transcribe_job_name=j.transcribe_job_name,
            error_message=j.error_message,
            retry_count=j.retry_count,
            started_at=j.started_at,
            completed_at=j.completed_at,
        )
    subs = [
        SubtitleTrackResponse(
            id=s.id,
            video_id=s.video_id,
            language=s.language,
            subtitle_s3_key=s.subtitle_s3_key,
            format=s.format,
            status=s.status,
            url=cf.build_subtitle_url(video.id, s.language) if s.status == "READY" else None,
            created_at=s.created_at,
        )
        for s in video.subtitles
    ]
    return VideoResponse(
        id=video.id,
        title=video.title,
        description=video.description,
        original_s3_key=video.original_s3_key,
        hls_s3_prefix=video.hls_s3_prefix,
        cloudfront_path=video.cloudfront_path,
        thumbnail_s3_key=video.thumbnail_s3_key,
        duration=video.duration,
        original_file_size=video.original_file_size,
        source_width=video.source_width,
        source_height=video.source_height,
        source_language=video.source_language,
        processing_status=video.processing_status,
        created_at=video.created_at,
        updated_at=video.updated_at,
        subtitles=subs,
        job=job_resp,
    )


@router.post("/upload-url", response_model=UploadUrlResponse, status_code=status.HTTP_201_CREATED)
def create_upload_url(
    payload: UploadUrlRequest,
    _admin: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Validate file metadata and generate a presigned S3 PUT URL for direct upload."""
    ext = validate_upload_request(
        filename=payload.filename,
        content_type=payload.content_type,
        file_size=payload.file_size,
        source_language=payload.source_language,
        settings=settings,
    )

    video_id = f"vid_{uuid.uuid4().hex[:12]}"
    s3 = S3Service(settings)
    s3_key = s3.build_original_key(video_id, ext)
    upload_url = s3.generate_presigned_upload_url(key=s3_key, content_type=payload.content_type)

    video = Video(
        id=video_id,
        title=payload.title.strip(),
        description=payload.description,
        original_s3_key=s3_key,
        original_file_size=payload.file_size,
        source_language=payload.source_language,
        processing_status=ProcessingStatus.UPLOADING.value,
    )
    db.add(video)
    db.commit()

    return UploadUrlResponse(
        video_id=video_id,
        upload_url=upload_url,
        s3_key=s3_key,
        expires_in_seconds=settings.presigned_upload_expiry_seconds,
        processing_status=video.processing_status,
    )


@router.put("/mock-s3-upload/{s3_key:path}", include_in_schema=False)
async def mock_s3_upload(
    s3_key: str,
    request: Request,
    settings: Settings = Depends(get_settings),
):
    """Local mock endpoint simulating direct browser PUT to S3 when AWS_MOCK_MODE=true."""
    if not settings.aws_mock_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not available in production AWS mode")
    body = await request.body()
    s3 = S3Service(settings)
    s3.put_bytes(s3_key, body, content_type=request.headers.get("content-type", "video/mp4"))
    return Response(status_code=status.HTTP_200_OK)


@router.post("/confirm-upload", response_model=ProcessingStatusResponse)
def confirm_upload(
    payload: ConfirmUploadRequest,
    _admin: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Verify original video exists in S3 and trigger processing idempotently."""
    video = db.query(Video).filter(Video.id == payload.video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    s3 = S3Service(settings)
    obj_meta = s3.object_exists(video.original_s3_key)
    if not obj_meta:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded object not found in S3. Complete the S3 upload before confirming.",
        )

    if payload.source_width:
        video.source_width = payload.source_width
    if payload.source_height:
        video.source_height = payload.source_height
    if payload.duration is not None:
        video.duration = payload.duration

    if video.processing_status == ProcessingStatus.UPLOADING.value:
        video.processing_status = ProcessingStatus.UPLOADED.value
        db.commit()

    processor = ProcessingService(settings=settings, s3_service=s3)
    job = processor.enqueue_or_start(db, video)
    db.refresh(video)

    return ProcessingStatusResponse(
        video_id=video.id,
        processing_status=video.processing_status,
        video_status=job.video_status,
        subtitle_status=job.subtitle_status,
        mediaconvert_job_id=job.mediaconvert_job_id,
        transcribe_job_name=job.transcribe_job_name,
        error_message=job.error_message,
        retry_count=job.retry_count,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


@router.post("/{video_id}/process", response_model=ProcessingStatusResponse)
def trigger_processing(
    video_id: str,
    _admin: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Trigger or resume processing for an uploaded video (idempotent)."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    if video.processing_status == ProcessingStatus.UPLOADING.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Video upload has not been confirmed yet")

    processor = ProcessingService(settings=settings)
    job = processor.enqueue_or_start(db, video)
    db.refresh(video)
    return ProcessingStatusResponse(
        video_id=video.id,
        processing_status=video.processing_status,
        video_status=job.video_status,
        subtitle_status=job.subtitle_status,
        mediaconvert_job_id=job.mediaconvert_job_id,
        transcribe_job_name=job.transcribe_job_name,
        error_message=job.error_message,
        retry_count=job.retry_count,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


@router.post("/{video_id}/retry", response_model=ProcessingStatusResponse)
def retry_processing(
    video_id: str,
    _admin: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Retry processing for a failed video."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    if video.processing_status not in (ProcessingStatus.FAILED.value, ProcessingStatus.UPLOADED.value):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot retry video in state '{video.processing_status}'",
        )

    processor = ProcessingService(settings=settings)
    job = processor.retry_processing(db, video)
    db.refresh(video)
    return ProcessingStatusResponse(
        video_id=video.id,
        processing_status=video.processing_status,
        video_status=job.video_status,
        subtitle_status=job.subtitle_status,
        mediaconvert_job_id=job.mediaconvert_job_id,
        transcribe_job_name=job.transcribe_job_name,
        error_message=job.error_message,
        retry_count=job.retry_count,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


@router.get("", response_model=VideoListResponse)
def list_videos(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """List videos with optional status filter."""
    query = db.query(Video)
    if status_filter:
        query = query.filter(Video.processing_status == status_filter)
    total = query.count()
    videos = query.order_by(Video.created_at.desc()).offset(offset).limit(limit).all()
    cf = CloudFrontService(settings)
    return VideoListResponse(items=[_to_video_response(v, cf) for v in videos], total=total)


@router.get("/{video_id}", response_model=VideoResponse)
def get_video(
    video_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Retrieve full metadata for a single video."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    return _to_video_response(video, CloudFrontService(settings))


@router.get("/{video_id}/status", response_model=ProcessingStatusResponse)
def get_video_status(
    video_id: str,
    db: Session = Depends(get_db),
):
    """Retrieve granular processing status for a video."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    job = db.query(VideoProcessingJob).filter(VideoProcessingJob.video_id == video_id).first()
    return ProcessingStatusResponse(
        video_id=video.id,
        processing_status=video.processing_status,
        video_status=job.video_status if job else "PENDING",
        subtitle_status=job.subtitle_status if job else "PENDING",
        mediaconvert_job_id=job.mediaconvert_job_id if job else None,
        transcribe_job_name=job.transcribe_job_name if job else None,
        error_message=job.error_message if job else None,
        retry_count=job.retry_count if job else 0,
        started_at=job.started_at if job else None,
        completed_at=job.completed_at if job else None,
    )
