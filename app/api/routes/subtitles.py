"""Subtitle listing route."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.database.connection import get_db
from app.models.video import Video
from app.schemas.subtitle import SubtitleTrackResponse
from app.services.cloudfront_service import CloudFrontService

router = APIRouter(prefix="/videos", tags=["subtitles"])


@router.get("/{video_id}/subtitles", response_model=List[SubtitleTrackResponse])
def list_subtitles(
    video_id: str,
    _user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """List available WebVTT subtitle tracks for a video."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    cf = CloudFrontService(settings)
    return [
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
