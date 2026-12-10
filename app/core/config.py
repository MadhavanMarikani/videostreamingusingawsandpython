"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "AWS Video Stream"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api"
    cors_origins: List[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"])

    # Security & Auth
    jwt_secret_key: str = "change-me-in-production-use-secrets-manager"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    admin_api_key: str = "dev-admin-key-change-in-production"

    # Database
    database_url: str = "sqlite:///./aws_video_stream.db"

    # AWS General
    aws_region: str = "us-east-1"
    aws_mock_mode: bool = True
    local_s3_mock_dir: str = ".local_s3_mock"

    # S3
    s3_bucket_name: str = "aws-video-stream-media"
    s3_original_prefix: str = "videos"
    presigned_upload_expiry_seconds: int = 900

    # MediaConvert
    mediaconvert_endpoint: str = ""
    mediaconvert_role_arn: str = ""
    mediaconvert_queue_arn: str = ""
    mediaconvert_job_template: str = ""
    hls_segment_duration_seconds: int = 4

    # Amazon Transcribe
    transcribe_output_bucket: str = "aws-video-stream-media"
    default_source_language: str = "en-US"
    supported_languages: List[str] = Field(
        default_factory=lambda: [
            "en-US",
            "en-GB",
            "ta-IN",
            "hi-IN",
            "es-ES",
            "fr-FR",
            "de-DE",
            "ja-JP",
        ]
    )

    # Subtitle formatting
    subtitle_max_chars_per_line: int = 42
    subtitle_max_lines: int = 2

    # Orchestration
    sqs_processing_queue_url: str = ""
    step_functions_state_machine_arn: str = ""

    # CloudFront
    cloudfront_domain: str = "d111111abcdef8.cloudfront.net"
    cloudfront_key_pair_id: str = ""
    cloudfront_private_key_secret_name: str = "aws-video-stream/cloudfront-private-key"
    cloudfront_private_key_pem: str = ""
    cloudfront_signed_cookie_ttl_seconds: int = 3600

    # Upload validation
    max_upload_size_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GiB
    allowed_video_extensions: str = ".mp4,.mov,.mkv,.webm"
    allowed_video_mime_types: str = "video/mp4,video/quicktime,video/x-matroska,video/webm"

    @property
    def allowed_extensions_set(self) -> set[str]:
        return {ext.strip().lower() for ext in self.allowed_video_extensions.split(",") if ext.strip()}

    @property
    def allowed_mime_types_set(self) -> set[str]:
        return {mime.strip().lower() for mime in self.allowed_video_mime_types.split(",") if mime.strip()}


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
