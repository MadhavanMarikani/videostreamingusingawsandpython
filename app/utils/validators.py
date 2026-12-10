"""Input validation utilities for video uploads and metadata."""

from pathlib import Path
from fastapi import HTTPException, status

from app.core.config import Settings


def validate_upload_request(
    filename: str,
    content_type: str,
    file_size: int,
    source_language: str,
    settings: Settings,
) -> str:
    """Validate filename extension, MIME type, file size, and language code.

    Returns the normalized lowercase file extension (e.g. '.mp4').
    """
    ext = Path(filename).suffix.lower()
    if not ext or ext not in settings.allowed_extensions_set:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext}'. Allowed: {sorted(settings.allowed_extensions_set)}",
        )

    normalized_mime = content_type.strip().lower()
    if normalized_mime not in settings.allowed_mime_types_set:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported MIME type '{content_type}'. Allowed: {sorted(settings.allowed_mime_types_set)}",
        )

    if file_size <= 0 or file_size > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File size must be between 1 byte and {settings.max_upload_size_bytes} bytes.",
        )

    if not source_language or len(source_language) < 2 or len(source_language) > 16:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid source_language code.",
        )

    return ext
