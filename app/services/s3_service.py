"""Amazon S3 service for presigned uploads and object management.

Supports real Boto3 S3 operations and a clearly separated local mock mode
when AWS_MOCK_MODE=true for offline development and automated testing.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import ClientError

from app.core.config import Settings, get_settings
from app.core.logging import get_logger, log_event

logger = get_logger(__name__)


class S3Service:
    """Wrapper around Amazon S3 with strict private bucket assumptions."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.bucket = self.settings.s3_bucket_name
        self.mock_mode = self.settings.aws_mock_mode
        self._client = None

        if self.mock_mode:
            Path(self.settings.local_s3_mock_dir).mkdir(parents=True, exist_ok=True)
        else:
            self._client = boto3.client("s3", region_name=self.settings.aws_region)

    def _mock_path(self, key: str) -> Path:
        safe_rel = Path(*[p for p in key.split("/") if p and p not in (".", "..")])
        return Path(self.settings.local_s3_mock_dir) / self.bucket / safe_rel

    def build_original_key(self, video_id: str, extension: str = ".mp4") -> str:
        ext = extension if extension.startswith(".") else f".{extension}"
        return f"{self.settings.s3_original_prefix}/{video_id}/original/source{ext}"

    def build_hls_prefix(self, video_id: str) -> str:
        return f"{self.settings.s3_original_prefix}/{video_id}/hls/"

    def build_subtitle_key(self, video_id: str, language: str) -> str:
        short_lang = language.split("-")[0].lower()
        return f"{self.settings.s3_original_prefix}/{video_id}/subtitles/{short_lang}.vtt"

    def build_transcription_key(self, video_id: str) -> str:
        return f"{self.settings.s3_original_prefix}/{video_id}/metadata/transcription.json"

    def build_thumbnail_key(self, video_id: str) -> str:
        return f"{self.settings.s3_original_prefix}/{video_id}/thumbnails/thumbnail.0000000.jpg"

    def generate_presigned_upload_url(
        self,
        key: str,
        content_type: str,
        expires_in: Optional[int] = None,
    ) -> str:
        """Generate a presigned PUT URL for direct browser-to-S3 upload."""
        ttl = expires_in or self.settings.presigned_upload_expiry_seconds
        if self.mock_mode:
            log_event(logger, 20, "s3_mock_presigned_url", key=key, ttl=ttl)
            # Local mock endpoint handled by FastAPI in dev/test mode
            return f"/api/videos/mock-s3-upload/{key}"

        return self._client.generate_presigned_url(
            ClientMethod="put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
            },
            ExpiresIn=ttl,
        )

    def object_exists(self, key: str) -> Optional[Dict[str, Any]]:
        """Check whether an object exists in S3 and return basic metadata, or None."""
        if self.mock_mode:
            path = self._mock_path(key)
            if not path.is_file():
                return None
            return {"ContentLength": path.stat().st_size, "Key": key}

        try:
            resp = self._client.head_object(Bucket=self.bucket, Key=key)
            return {
                "ContentLength": resp.get("ContentLength", 0),
                "ContentType": resp.get("ContentType"),
                "ETag": resp.get("ETag"),
                "Key": key,
            }
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey"):
                return None
            raise

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        """Upload raw bytes to S3 (used for WebVTT, mock HLS manifests, etc.)."""
        if self.mock_mode:
            path = self._mock_path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return

        self._client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    def get_bytes(self, key: str) -> bytes:
        """Download an S3 object as bytes."""
        if self.mock_mode:
            path = self._mock_path(key)
            if not path.is_file():
                raise FileNotFoundError(f"Mock S3 object not found: {key}")
            return path.read_bytes()

        resp = self._client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def list_objects(self, prefix: str) -> List[Dict[str, Any]]:
        """List objects under a prefix with their sizes."""
        if self.mock_mode:
            base = self._mock_path(prefix)
            if not base.exists():
                return []
            root = Path(self.settings.local_s3_mock_dir) / self.bucket
            results = []
            for p in base.rglob("*"):
                if p.is_file():
                    rel = p.relative_to(root).as_posix()
                    results.append({"Key": rel, "Size": p.stat().st_size})
            return results

        paginator = self._client.get_paginator("list_objects_v2")
        items: List[Dict[str, Any]] = []
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                items.append({"Key": obj["Key"], "Size": obj["Size"]})
        return items

    def total_prefix_size(self, prefix: str) -> int:
        """Compute total stored bytes under an S3 prefix."""
        return sum(obj["Size"] for obj in self.list_objects(prefix))
