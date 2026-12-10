"""Pydantic schemas for WebVTT subtitle tracks."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class SubtitleTrackResponse(BaseModel):
    id: int
    video_id: str
    language: str
    subtitle_s3_key: str
    format: str
    status: str
    url: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}
