"""CloudFront playback authorization, mock CDN serving, and playback progress routes."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.database.connection import get_db
from app.models.playback_progress import VideoPlaybackProgress
from app.models.video import ProcessingStatus, Video
from app.schemas.playback import PlaybackProgressRequest, PlaybackProgressResponse, PlaybackResponse
from app.schemas.subtitle import SubtitleTrackResponse
from app.services.cloudfront_service import CloudFrontService
from app.services.s3_service import S3Service

router = APIRouter(prefix="/videos", tags=["playback"])


@router.get("/{video_id}/play", response_model=PlaybackResponse)
def authorize_playback(
    video_id: str,
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Authorize playback and return CloudFront master playlist URL, subtitles, and signed cookies."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    if video.processing_status != ProcessingStatus.READY.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Video is not ready for playback (current status: {video.processing_status})",
        )

    cf = CloudFrontService(settings)
    signed_cookies = cf.generate_signed_cookies(video.id)
    for cookie_name, cookie_val in signed_cookies.items():
        response.set_cookie(
            key=cookie_name,
            value=cookie_val,
            httponly=True,
            secure=not settings.debug,
            samesite="lax",
            max_age=settings.cloudfront_signed_cookie_ttl_seconds,
        )

    progress = (
        db.query(VideoPlaybackProgress)
        .filter(VideoPlaybackProgress.video_id == video.id, VideoPlaybackProgress.user_id == user.user_id)
        .first()
    )

    subtitles = [
        SubtitleTrackResponse(
            id=s.id,
            video_id=s.video_id,
            language=s.language,
            subtitle_s3_key=s.subtitle_s3_key,
            format=s.format,
            status=s.status,
            url=cf.build_subtitle_url(video.id, s.language),
            created_at=s.created_at,
        )
        for s in video.subtitles
        if s.status == "READY"
    ]

    return PlaybackResponse(
        video_id=video.id,
        title=video.title,
        master_playlist_url=cf.build_master_playlist_url(video.id),
        thumbnail_url=cf.build_thumbnail_url(video.id) if video.thumbnail_s3_key else None,
        subtitles=subtitles,
        signed_cookies=signed_cookies,
        resume_position_sec=progress.playback_position if progress else 0.0,
    )


@router.get("/{video_id}/mock-cdn/{asset_path:path}", include_in_schema=False)
def serve_mock_cdn_asset(
    video_id: str,
    asset_path: str,
    settings: Settings = Depends(get_settings),
):
    """Serve HLS manifests, segments, thumbnails, and WebVTT locally when AWS_MOCK_MODE=true."""
    if not settings.aws_mock_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not available in production AWS mode")

    s3 = S3Service(settings)
    s3_key = f"{settings.s3_original_prefix}/{video_id}/{asset_path}"
    try:
        data = s3.get_bytes(s3_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found") from exc

    if asset_path.endswith(".m3u8"):
        media_type = "application/vnd.apple.mpegurl"
    elif asset_path.endswith(".ts"):
        media_type = "video/MP2T"
    elif asset_path.endswith(".vtt"):
        media_type = "text/vtt; charset=utf-8"
    elif asset_path.endswith(".jpg") or asset_path.endswith(".jpeg"):
        media_type = "image/jpeg"
    else:
        media_type = "application/octet-stream"

    return Response(content=data, media_type=media_type)


@router.post("/{video_id}/progress", response_model=PlaybackProgressResponse)
def update_playback_progress(
    video_id: str,
    payload: PlaybackProgressRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record user playback position and completion status."""
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")

    progress = (
        db.query(VideoPlaybackProgress)
        .filter(VideoPlaybackProgress.video_id == video_id, VideoPlaybackProgress.user_id == user.user_id)
        .first()
    )
    if progress is None:
        progress = VideoPlaybackProgress(
            user_id=user.user_id,
            video_id=video_id,
            playback_position=payload.playback_position,
            completed=payload.completed,
        )
        db.add(progress)
    else:
        progress.playback_position = payload.playback_position
        progress.completed = payload.completed

    db.commit()
    db.refresh(progress)
    return progress
