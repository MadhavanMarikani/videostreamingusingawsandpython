"""Amazon CloudFront signed cookie and signed URL delivery service."""

import base64
import json
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

import boto3
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def _cloudfront_b64(data: bytes) -> str:
    """Encode bytes using CloudFront's URL-safe base64 character mapping."""
    return (
        base64.b64encode(data)
        .decode("ascii")
        .replace("+", "-")
        .replace("=", "_")
        .replace("/", "~")
    )


class CloudFrontService:
    """Generates authorized CloudFront playback URLs and signed cookies."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self._cached_private_key = None

    def _load_private_key(self):
        if self._cached_private_key is not None:
            return self._cached_private_key

        pem_str = self.settings.cloudfront_private_key_pem
        if not pem_str and not self.settings.aws_mock_mode and self.settings.cloudfront_private_key_secret_name:
            sm = boto3.client("secretsmanager", region_name=self.settings.aws_region)
            resp = sm.get_secret_value(SecretId=self.settings.cloudfront_private_key_secret_name)
            pem_str = resp.get("SecretString", "")

        if not pem_str:
            return None

        normalized = pem_str.replace("\\n", "\n").encode("utf-8")
        self._cached_private_key = serialization.load_pem_private_key(normalized, password=None)
        return self._cached_private_key

    def _rsa_sign(self, message: bytes) -> str:
        private_key = self._load_private_key()
        if private_key is None:
            raise RuntimeError("CloudFront private key is not configured.")
        signature = private_key.sign(message, padding.PKCS1v15(), hashes.SHA1())
        return _cloudfront_b64(signature)

    def build_master_playlist_url(self, video_id: str) -> str:
        if self.settings.aws_mock_mode:
            return f"/api/videos/{video_id}/mock-cdn/hls/master.m3u8"
        return f"https://{self.settings.cloudfront_domain}/{self.settings.s3_original_prefix}/{video_id}/hls/master.m3u8"

    def build_subtitle_url(self, video_id: str, language: str) -> str:
        short_lang = language.split("-")[0].lower()
        if self.settings.aws_mock_mode:
            return f"/api/videos/{video_id}/mock-cdn/subtitles/{short_lang}.vtt"
        return f"https://{self.settings.cloudfront_domain}/{self.settings.s3_original_prefix}/{video_id}/subtitles/{short_lang}.vtt"

    def build_thumbnail_url(self, video_id: str) -> str:
        if self.settings.aws_mock_mode:
            return f"/api/videos/{video_id}/mock-cdn/thumbnails/thumbnail.0000000.jpg"
        return f"https://{self.settings.cloudfront_domain}/{self.settings.s3_original_prefix}/{video_id}/thumbnails/thumbnail.0000000.jpg"

    def generate_signed_cookies(self, video_id: str, ttl_seconds: Optional[int] = None) -> Dict[str, str]:
        """Generate CloudFront signed cookies scoped to videos/{video_id}/*."""
        ttl = ttl_seconds or self.settings.cloudfront_signed_cookie_ttl_seconds
        expire_epoch = int((datetime.now(timezone.utc) + timedelta(seconds=ttl)).timestamp())

        if self.settings.aws_mock_mode or not self.settings.cloudfront_key_pair_id:
            return {
                "CloudFront-Policy": _cloudfront_b64(f"mock-policy-{video_id}-{expire_epoch}".encode("utf-8")),
                "CloudFront-Signature": "mock-signature",
                "CloudFront-Key-Pair-Id": self.settings.cloudfront_key_pair_id or "MOCK_KEY_PAIR_ID",
            }

        resource_pattern = (
            f"https://{self.settings.cloudfront_domain}/"
            f"{self.settings.s3_original_prefix}/{video_id}/*"
        )
        policy = {
            "Statement": [
                {
                    "Resource": resource_pattern,
                    "Condition": {"DateLessThan": {"AWS:EpochTime": expire_epoch}},
                }
            ]
        }
        policy_bytes = json.dumps(policy, separators=(",", ":")).encode("utf-8")
        return {
            "CloudFront-Policy": _cloudfront_b64(policy_bytes),
            "CloudFront-Signature": self._rsa_sign(policy_bytes),
            "CloudFront-Key-Pair-Id": self.settings.cloudfront_key_pair_id,
        }
