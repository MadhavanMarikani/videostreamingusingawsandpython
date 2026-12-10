"""SQLAlchemy model for VIDEOS table."""

import enum
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, DateTime, Float, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class ProcessingStatus(str, enum.Enum):
    """Lifecycle states for video upload and processing."""

    UPLOADING = "UPLOADING"
    UPLOADED = "UPLOADED"
    QUEUED = "QUEUED"
    TRANSCODING = "TRANSCODING"
    TRANSCRIBING = "TRANSCRIBING"
    GENERATING_SUBTITLES = "GENERATING_SUBTITLES"
    FINALIZING = "FINALIZING"
    READY = "READY"
    FAILED = "FAILED"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Video(Base):
    """Represents an uploaded video and its processed HLS/CloudFront metadata."""

    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    original_s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    hls_s3_prefix: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    cloudfront_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    thumbnail_s3_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    duration: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    original_file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_width: Mapped[Optional[int]] = mapped_column(nullable=True)
    source_height: Mapped[Optional[int]] = mapped_column(nullable=True)
    source_language: Mapped[str] = mapped_column(String(16), nullable=False, default="en-US")
    processing_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ProcessingStatus.UPLOADING.value, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    processing_jobs = relationship(
        "VideoProcessingJob", back_populates="video", cascade="all, delete-orphan", lazy="selectin"
    )
    subtitles = relationship(
        "VideoSubtitle", back_populates="video", cascade="all, delete-orphan", lazy="selectin"
    )
    playback_progress = relationship(
        "VideoPlaybackProgress", back_populates="video", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_videos_created_at", "created_at"),)
