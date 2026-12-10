"""SQLAlchemy model for VIDEO_PROCESSING_JOBS table."""

import enum
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class BranchStatus(str, enum.Enum):
    """Status for independent MediaConvert and Transcribe/Subtitle branches."""

    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class VideoProcessingJob(Base):
    """Tracks MediaConvert and Transcribe/Subtitle execution for a video."""

    __tablename__ = "video_processing_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    mediaconvert_job_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    transcribe_job_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    step_function_execution_arn: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    video_status: Mapped[str] = mapped_column(String(32), nullable=False, default=BranchStatus.PENDING.value)
    subtitle_status: Mapped[str] = mapped_column(String(32), nullable=False, default=BranchStatus.PENDING.value)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mediaconvert_duration_sec: Mapped[Optional[float]] = mapped_column(nullable=True)
    transcribe_duration_sec: Mapped[Optional[float]] = mapped_column(nullable=True)
    subtitle_gen_duration_sec: Mapped[Optional[float]] = mapped_column(nullable=True)
    output_storage_bytes: Mapped[Optional[int]] = mapped_column(nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    video = relationship("Video", back_populates="processing_jobs")

    __table_args__ = (Index("ix_processing_jobs_status", "video_status", "subtitle_status"),)
