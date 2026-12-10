"""Video processing and playback analytics route."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser, require_admin
from app.database.connection import get_db
from app.models.playback_progress import VideoPlaybackProgress
from app.models.processing_job import VideoProcessingJob
from app.models.video import Video
from app.schemas.video import VideoAnalyticsResponse

router = APIRouter(prefix="/videos", tags=["analytics"])


@router.get("/{video_id}/analytics", response_model=VideoAnalyticsResponse)
def get_video_analytics(
    video_id: str,
    _admin: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Return processing durations, storage usage, and playback engagement metrics."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    job = db.query(VideoProcessingJob).filter(VideoProcessingJob.video_id == video_id).first()
    total_sec = None
    if job and job.started_at and job.completed_at:
        total_sec = round((job.completed_at - job.started_at).total_seconds(), 3)

    stats = (
        db.query(
            func.count(VideoPlaybackProgress.id),
            func.coalesce(func.avg(VideoPlaybackProgress.playback_position), 0.0),
        )
        .filter(VideoPlaybackProgress.video_id == video_id)
        .one()
    )
    completed_count = (
        db.query(func.count(VideoPlaybackProgress.id))
        .filter(VideoPlaybackProgress.video_id == video_id, VideoPlaybackProgress.completed.is_(True))
        .scalar()
        or 0
    )

    return VideoAnalyticsResponse(
        video_id=video.id,
        processing_status=video.processing_status,
        mediaconvert_duration_sec=job.mediaconvert_duration_sec if job else None,
        transcribe_duration_sec=job.transcribe_duration_sec if job else None,
        subtitle_gen_duration_sec=job.subtitle_gen_duration_sec if job else None,
        total_processing_sec=total_sec,
        output_storage_bytes=job.output_storage_bytes if job else None,
        total_viewers=int(stats[0] or 0),
        completed_viewers=int(completed_count),
        average_position_sec=round(float(stats[1] or 0.0), 2),
    )
