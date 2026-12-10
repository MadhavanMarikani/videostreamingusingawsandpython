"""Pydantic schemas for CloudFront playback authorization and progress tracking."""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.subtitle import SubtitleTrackResponse


class PlaybackResponse(BaseModel):
    video_id: str
    title: str
    master_playlist_url: str
    thumbnail_url: Optional[str] = None
    subtitles: List[SubtitleTrackResponse] = Field(default_factory=list)
    signed_cookies: Dict[str, str] = Field(default_factory=dict)
    resume_position_sec: float = 0.0
    delivery_mode: str = "cloudfront_signed_cookies"
    drm_note: str = "Signed cookies/URLs enforce access control; DRM (Widevine/FairPlay) is a separate future capability."


class PlaybackProgressRequest(BaseModel):
    playback_position: float = Field(..., ge=0.0)
    completed: bool = False


class PlaybackProgressResponse(BaseModel):
    video_id: str
    user_id: str
    playback_position: float
    completed: bool
    updated_at: datetime

    model_config = {"from_attributes": True}
