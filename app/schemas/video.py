"""Pydantic schemas for video upload, metadata, status, and analytics."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.subtitle import SubtitleTrackResponse


class UploadUrlRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content_type: str = Field(..., min_length=1, max_length=128)
    file_size: int = Field(..., gt=0)
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    source_language: str = Field(default="en-US", min_length=2, max_length=16)


class UploadUrlResponse(BaseModel):
    video_id: str
    upload_url: str
    s3_key: str
    expires_in_seconds: int
    processing_status: str


class ConfirmUploadRequest(BaseModel):
    video_id: str = Field(..., min_length=1, max_length=64)
    source_width: Optional[int] = Field(default=None, gt=0)
    source_height: Optional[int] = Field(default=None, gt=0)
    duration: Optional[float] = Field(default=None, ge=0.0)


class ProcessingStatusResponse(BaseModel):
    video_id: str
    processing_status: str
    video_status: str
    subtitle_status: str
    mediaconvert_job_id: Optional[str] = None
    transcribe_job_name: Optional[str] = None
    error_message: Optional[str] = None
    retry_count: int = 0
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class VideoResponse(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    original_s3_key: str
    hls_s3_prefix: Optional[str] = None
    cloudfront_path: Optional[str] = None
    thumbnail_s3_key: Optional[str] = None
    duration: Optional[float] = None
    original_file_size: int
    source_width: Optional[int] = None
    source_height: Optional[int] = None
    source_language: str
    processing_status: str
    created_at: datetime
    updated_at: datetime
    subtitles: List[SubtitleTrackResponse] = Field(default_factory=list)
    job: Optional[ProcessingStatusResponse] = None

    model_config = {"from_attributes": True}


class VideoListResponse(BaseModel):
    items: List[VideoResponse]
    total: int


class VideoAnalyticsResponse(BaseModel):
    video_id: str
    processing_status: str
    mediaconvert_duration_sec: Optional[float] = None
    transcribe_duration_sec: Optional[float] = None
    subtitle_gen_duration_sec: Optional[float] = None
    total_processing_sec: Optional[float] = None
    output_storage_bytes: Optional[int] = None
    total_viewers: int = 0
    completed_viewers: int = 0
    average_position_sec: float = 0.0
