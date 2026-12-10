"""AWS Elemental MediaConvert integration for adaptive HLS packaging and thumbnails."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import uuid

import boto3

from app.core.config import Settings, get_settings
from app.core.logging import get_logger, log_event
from app.services.s3_service import S3Service

logger = get_logger(__name__)


@dataclass(frozen=True)
class HLSProfile:
    name: str
    width: int
    height: int
    bitrate: int
    audio_bitrate: int = 96000


DEFAULT_HLS_PROFILES: List[HLSProfile] = [
    HLSProfile(name="360p", width=640, height=360, bitrate=800_000, audio_bitrate=96_000),
    HLSProfile(name="480p", width=854, height=480, bitrate=1_400_000, audio_bitrate=96_000),
    HLSProfile(name="720p", width=1280, height=720, bitrate=2_800_000, audio_bitrate=128_000),
    HLSProfile(name="1080p", width=1920, height=1080, bitrate=5_000_000, audio_bitrate=128_000),
]


def select_output_profiles(
    source_width: Optional[int],
    source_height: Optional[int],
    profiles: Optional[List[HLSProfile]] = None,
) -> List[HLSProfile]:
    """Select source-compatible HLS profiles without upscaling low-resolution videos."""
    available = profiles or DEFAULT_HLS_PROFILES
    if not source_height:
        # Unknown source dimensions: default to safe 360p + 480p + 720p ladder
        return [p for p in available if p.height <= 720]

    compatible = [p for p in available if p.height <= source_height]
    if not compatible:
        # Source is smaller than 360p; emit a single profile matching source height (min 240p)
        target_h = max(240, source_height - (source_height % 2))
        target_w = max(320, (source_width or int(target_h * 16 / 9)))
        target_w = target_w - (target_w % 2)
        return [HLSProfile(name=f"{target_h}p", width=target_w, height=target_h, bitrate=500_000)]
    return compatible


class MediaConvertService:
    """Manages AWS Elemental MediaConvert jobs for HLS transcoding."""

    def __init__(self, settings: Optional[Settings] = None, s3_service: Optional[S3Service] = None):
        self.settings = settings or get_settings()
        self.s3 = s3_service or S3Service(self.settings)
        self.mock_mode = self.settings.aws_mock_mode
        self._client = None

    def _get_client(self):
        if self._client is not None:
            return self._client
        endpoint = self.settings.mediaconvert_endpoint
        if not endpoint:
            discovery = boto3.client("mediaconvert", region_name=self.settings.aws_region)
            endpoints = discovery.describe_endpoints(MaxResults=1)
            endpoint = endpoints["Endpoints"][0]["Url"]
        self._client = boto3.client(
            "mediaconvert",
            region_name=self.settings.aws_region,
            endpoint_url=endpoint,
        )
        return self._client

    def build_job_settings(
        self,
        video_id: str,
        input_s3_key: str,
        source_width: Optional[int] = None,
        source_height: Optional[int] = None,
        duration_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Build MediaConvert job settings for adaptive HLS + thumbnail capture."""
        bucket = self.settings.s3_bucket_name
        input_uri = f"s3://{bucket}/{input_s3_key}"
        hls_dest = f"s3://{bucket}/{self.s3.build_hls_prefix(video_id)}master"
        thumb_dest = f"s3://{bucket}/{self.settings.s3_original_prefix}/{video_id}/thumbnails/thumbnail"

        profiles = select_output_profiles(source_width, source_height)
        # Use shorter 2s segments for very short videos (e.g. 5s) so playlists have multiple segments
        seg_len = 2 if (duration_sec is not None and duration_sec <= 10.0) else self.settings.hls_segment_duration_seconds

        hls_outputs = []
        for prof in profiles:
            hls_outputs.append(
                {
                    "NameModifier": f"_{prof.name}",
                    "ContainerSettings": {"Container": "M3U8"},
                    "VideoDescription": {
                        "Width": prof.width,
                        "Height": prof.height,
                        "CodecSettings": {
                            "Codec": "H_264",
                            "H264Settings": {
                                "RateControlMode": "QVBR",
                                "MaxBitrate": prof.bitrate,
                                "QvbrSettings": {"QvbrQualityLevel": 7},
                                "GopSize": 2.0,
                                "GopSizeUnits": "SECONDS",
                                "GopClosedCadence": 1,
                                "SceneChangeDetect": "TRANSITION_DETECTION",
                            },
                        },
                    },
                    "AudioDescriptions": [
                        {
                            "CodecSettings": {
                                "Codec": "AAC",
                                "AacSettings": {
                                    "Bitrate": prof.audio_bitrate,
                                    "CodingMode": "CODING_MODE_2_0",
                                    "SampleRate": 48000,
                                },
                            }
                        }
                    ],
                }
            )

        return {
            "Inputs": [
                {
                    "FileInput": input_uri,
                    "AudioSelectors": {"Audio Selector 1": {"DefaultSelection": "DEFAULT"}},
                    "VideoSelector": {},
                }
            ],
            "OutputGroups": [
                {
                    "Name": "Apple HLS",
                    "OutputGroupSettings": {
                        "Type": "HLS_GROUP_SETTINGS",
                        "HlsGroupSettings": {
                            "Destination": hls_dest,
                            "SegmentLength": seg_len,
                            "MinSegmentLength": 1,
                            "ManifestDurationFormat": "INTEGER",
                            "SegmentControl": "SEGMENTED_FILES",
                            "DirectoryStructure": "SUBDIRECTORY_PER_STREAM",
                            "StreamInfResolution": "INCLUDE",
                            "ClientCache": "ENABLED",
                            "CodecSpecification": "RFC_4281",
                        },
                    },
                    "Outputs": hls_outputs,
                },
                {
                    "Name": "Thumbnails",
                    "OutputGroupSettings": {
                        "Type": "FILE_GROUP_SETTINGS",
                        "FileGroupSettings": {"Destination": thumb_dest},
                    },
                    "Outputs": [
                        {
                            "ContainerSettings": {"Container": "RAW"},
                            "VideoDescription": {
                                "Width": 640,
                                "Height": 360,
                                "CodecSettings": {
                                    "Codec": "FRAME_CAPTURE",
                                    "FrameCaptureSettings": {
                                        "FramerateNumerator": 1,
                                        "FramerateDenominator": 5,
                                        "MaxCaptures": 1,
                                        "Quality": 80,
                                    },
                                },
                            },
                        }
                    ],
                },
            ],
        }

    def create_hls_job(
        self,
        video_id: str,
        input_s3_key: str,
        source_width: Optional[int] = None,
        source_height: Optional[int] = None,
        duration_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Submit a MediaConvert HLS transcoding job (or mock manifests in AWS_MOCK_MODE)."""
        if self.mock_mode:
            job_id = f"mock-mc-{uuid.uuid4().hex[:12]}"
            profiles = select_output_profiles(source_width, source_height)
            self._write_mock_hls_outputs(video_id, profiles, duration_sec or 10.0)
            log_event(logger, 20, "mediaconvert_mock_job_created", video_id=video_id, job_id=job_id)
            return {
                "job_id": job_id,
                "status": "COMPLETE",
                "profiles": [p.name for p in profiles],
                "hls_prefix": self.s3.build_hls_prefix(video_id),
                "thumbnail_key": self.s3.build_thumbnail_key(video_id),
            }

        if not self.settings.mediaconvert_role_arn:
            raise ValueError("MEDIACONVERT_ROLE_ARN must be configured when AWS_MOCK_MODE=false")

        client = self._get_client()
        job_settings = self.build_job_settings(
            video_id=video_id,
            input_s3_key=input_s3_key,
            source_width=source_width,
            source_height=source_height,
            duration_sec=duration_sec,
        )
        create_kwargs: Dict[str, Any] = {
            "Role": self.settings.mediaconvert_role_arn,
            "Settings": job_settings,
            "UserMetadata": {"video_id": video_id},
        }
        if self.settings.mediaconvert_queue_arn:
            create_kwargs["Queue"] = self.settings.mediaconvert_queue_arn
        if self.settings.mediaconvert_job_template:
            create_kwargs["JobTemplate"] = self.settings.mediaconvert_job_template

        resp = client.create_job(**create_kwargs)
        job = resp["Job"]
        log_event(logger, 20, "mediaconvert_job_submitted", video_id=video_id, job_id=job["Id"])
        return {
            "job_id": job["Id"],
            "status": job["Status"],
            "hls_prefix": self.s3.build_hls_prefix(video_id),
            "thumbnail_key": self.s3.build_thumbnail_key(video_id),
        }

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        """Query MediaConvert job status."""
        if self.mock_mode and job_id.startswith("mock-mc-"):
            return {"job_id": job_id, "status": "COMPLETE", "error_message": None}

        client = self._get_client()
        resp = client.get_job(Id=job_id)
        job = resp["Job"]
        return {
            "job_id": job["Id"],
            "status": job["Status"],
            "error_message": job.get("ErrorMessage"),
        }

    def _write_mock_hls_outputs(self, video_id: str, profiles: List[HLSProfile], duration_sec: float) -> None:
        """Write valid HLS master and variant playlists in mock S3 storage for dev/testing."""
        hls_prefix = self.s3.build_hls_prefix(video_id)
        master_lines = ["#EXTM3U", "#EXT-X-VERSION:3"]
        seg_dur = 2 if duration_sec <= 10.0 else self.settings.hls_segment_duration_seconds
        num_segs = max(1, int((duration_sec + seg_dur - 1) // seg_dur))

        for prof in profiles:
            variant_rel = f"master_{prof.name}/master_{prof.name}.m3u8"
            master_lines.append(
                f"#EXT-X-STREAM-INF:BANDWIDTH={prof.bitrate},RESOLUTION={prof.width}x{prof.height}"
            )
            master_lines.append(variant_rel)

            variant_lines = [
                "#EXTM3U",
                "#EXT-X-VERSION:3",
                f"#EXT-X-TARGETDURATION:{seg_dur}",
                "#EXT-X-MEDIA-SEQUENCE:0",
                "#EXT-X-PLAYLIST-TYPE:VOD",
            ]
            for idx in range(num_segs):
                seg_name = f"master_{prof.name}_{idx:05d}.ts"
                variant_lines.append(f"#EXTINF:{float(seg_dur):.3f},")
                variant_lines.append(seg_name)
                self.s3.put_bytes(
                    f"{hls_prefix}master_{prof.name}/{seg_name}",
                    b"MOCK_TS_SEGMENT",
                    content_type="video/MP2T",
                )
            variant_lines.append("#EXT-X-ENDLIST")
            self.s3.put_bytes(
                f"{hls_prefix}{variant_rel}",
                ("\n".join(variant_lines) + "\n").encode("utf-8"),
                content_type="application/vnd.apple.mpegurl",
            )

        self.s3.put_bytes(
            f"{hls_prefix}master.m3u8",
            ("\n".join(master_lines) + "\n").encode("utf-8"),
            content_type="application/vnd.apple.mpegurl",
        )
        # Mock thumbnail placeholder
        self.s3.put_bytes(self.s3.build_thumbnail_key(video_id), b"MOCK_JPEG", content_type="image/jpeg")
