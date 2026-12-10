"""Unit tests for MediaConvert profile selection and job configuration."""

from app.services.mediaconvert_service import MediaConvertService, select_output_profiles


def test_no_upscaling_for_low_res_sources():
    profiles_480 = select_output_profiles(854, 480)
    assert [p.name for p in profiles_480] == ["360p", "480p"]

    profiles_360 = select_output_profiles(640, 360)
    assert [p.name for p in profiles_360] == ["360p"]

    profiles_1080 = select_output_profiles(1920, 1080)
    assert [p.name for p in profiles_1080] == ["360p", "480p", "720p", "1080p"]


def test_short_video_uses_2s_hls_segments():
    mc = MediaConvertService()
    job_5s = mc.build_job_settings(
        video_id="vid_short",
        input_s3_key="videos/vid_short/original/source.mp4",
        source_width=1280,
        source_height=720,
        duration_sec=5.0,
    )
    hls_group = job_5s["OutputGroups"][0]["OutputGroupSettings"]["HlsGroupSettings"]
    assert hls_group["SegmentLength"] == 2
    assert len(job_5s["OutputGroups"][0]["Outputs"]) == 3  # 360p, 480p, 720p
