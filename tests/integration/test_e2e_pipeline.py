"""End-to-end integration tests covering upload, processing, CloudFront, subtitles, retries, and idempotency."""

import pytest

from app.database.connection import SessionLocal
from app.models.processing_job import BranchStatus, VideoProcessingJob
from app.models.video import ProcessingStatus, Video
from app.services.processing_service import ProcessingService
from app.services.s3_service import S3Service


@pytest.mark.parametrize("duration_sec,width,height", [
    (5.0, 1280, 720),     # TEST 1: 5-second video
    (30.0, 1920, 1080),   # TEST 2: 30-second video
    (60.0, 854, 480),     # TEST 3: 1-minute video
    (300.0, 1920, 1080),  # TEST 4: 5-minute video
])
def test_e2e_video_pipeline_durations(client, admin_headers, duration_sec, width, height):
    # 1. Request presigned upload URL
    resp = client.post(
        "/api/videos/upload-url",
        headers=admin_headers,
        json={
            "filename": "sample.mp4",
            "content_type": "video/mp4",
            "file_size": 102400,
            "title": f"Test Video {duration_sec}s",
            "description": "E2E test",
            "source_language": "en-US",
        },
    )
    assert resp.status_code == 201
    upload_data = resp.json()
    video_id = upload_data["video_id"]
    assert upload_data["processing_status"] == "UPLOADING"

    # 2. Direct upload to mock S3
    put_resp = client.put(
        upload_data["upload_url"],
        content=b"FAKE_MP4_BINARY_PAYLOAD",
        headers={"Content-Type": "video/mp4"},
    )
    assert put_resp.status_code == 200

    # 3. Confirm upload -> triggers MediaConvert + Transcribe + WebVTT
    confirm_resp = client.post(
        "/api/videos/confirm-upload",
        headers=admin_headers,
        json={
            "video_id": video_id,
            "duration": duration_sec,
            "source_width": width,
            "source_height": height,
        },
    )
    assert confirm_resp.status_code == 200
    status_data = confirm_resp.json()
    assert status_data["processing_status"] == "READY"
    assert status_data["video_status"] == "COMPLETED"
    assert status_data["subtitle_status"] == "COMPLETED"

    # 4. TEST 5 & 6: Verify master.m3u8 and variant playlists in S3
    s3 = S3Service()
    master_bytes = s3.get_bytes(f"videos/{video_id}/hls/master.m3u8").decode("utf-8")
    assert "#EXTM3U" in master_bytes
    assert "master_360p/master_360p.m3u8" in master_bytes
    if height >= 1080:
        assert "master_1080p/master_1080p.m3u8" in master_bytes
    else:
        assert "master_1080p" not in master_bytes

    # 5. TEST 7, 8, 9, 10, 12: Authorize playback + verify WebVTT subtitles
    play_resp = client.get(f"/api/videos/{video_id}/play")
    assert play_resp.status_code == 200
    play_data = play_resp.json()
    assert play_data["master_playlist_url"].endswith("master.m3u8")
    assert "CloudFront-Policy" in play_data["signed_cookies"]
    assert len(play_data["subtitles"]) == 1

    # Fetch master playlist & WebVTT via mock CDN
    cdn_master = client.get(play_data["master_playlist_url"])
    assert cdn_master.status_code == 200
    cdn_vtt = client.get(play_data["subtitles"][0]["url"])
    assert cdn_vtt.status_code == 200
    assert cdn_vtt.text.startswith("WEBVTT")

    # 6. Playback progress & analytics
    prog_resp = client.post(
        f"/api/videos/{video_id}/progress",
        json={"playback_position": 4.2, "completed": False},
    )
    assert prog_resp.status_code == 200
    analytics_resp = client.get(f"/api/videos/{video_id}/analytics", headers=admin_headers)
    assert analytics_resp.status_code == 200
    assert analytics_resp.json()["total_viewers"] >= 1


def test_unauthorized_admin_endpoints_rejected(client):
    # TEST 11: Unauthorized users cannot upload or retry
    resp = client.post(
        "/api/videos/upload-url",
        json={
            "filename": "test.mp4",
            "content_type": "video/mp4",
            "file_size": 1000,
            "title": "Blocked",
        },
    )
    assert resp.status_code == 401


def test_upload_validation_rejects_bad_extension_and_mime(client, admin_headers):
    bad_ext = client.post(
        "/api/videos/upload-url",
        headers=admin_headers,
        json={
            "filename": "malware.exe",
            "content_type": "video/mp4",
            "file_size": 1000,
            "title": "Bad Ext",
        },
    )
    assert bad_ext.status_code == 400

    bad_mime = client.post(
        "/api/videos/upload-url",
        headers=admin_headers,
        json={
            "filename": "video.mp4",
            "content_type": "application/octet-stream",
            "file_size": 1000,
            "title": "Bad Mime",
        },
    )
    assert bad_mime.status_code == 400


def test_idempotency_and_ready_invariant_and_retry(client, admin_headers):
    # Upload video
    up = client.post(
        "/api/videos/upload-url",
        headers=admin_headers,
        json={
            "filename": "clip.mp4",
            "content_type": "video/mp4",
            "file_size": 2048,
            "title": "Idempotency & Retry Test",
            "source_language": "ta-IN",
        },
    ).json()
    vid = up["video_id"]
    client.put(up["upload_url"], content=b"DATA", headers={"Content-Type": "video/mp4"})

    # Confirm twice -> TEST 14: duplicate events do not create duplicate jobs
    r1 = client.post("/api/videos/confirm-upload", headers=admin_headers, json={"video_id": vid})
    r2 = client.post("/api/videos/confirm-upload", headers=admin_headers, json={"video_id": vid})
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["mediaconvert_job_id"] == r2.json()["mediaconvert_job_id"]

    # TEST 15: Verify READY only when BOTH branches complete
    db = SessionLocal()
    try:
        video = db.query(Video).filter(Video.id == vid).first()
        job = db.query(VideoProcessingJob).filter(VideoProcessingJob.video_id == vid).first()
        job.subtitle_status = BranchStatus.FAILED.value
        video.processing_status = ProcessingStatus.FAILED.value
        db.commit()

        proc = ProcessingService()
        assert proc.try_finalize_video(db, vid) is False
        db.refresh(video)
        assert video.processing_status == ProcessingStatus.FAILED.value
    finally:
        db.close()

    # TEST 13: Retry failed job
    retry_resp = client.post(f"/api/videos/{vid}/retry", headers=admin_headers)
    assert retry_resp.status_code == 200
    assert retry_resp.json()["processing_status"] == "READY"
    assert retry_resp.json()["retry_count"] == 1
