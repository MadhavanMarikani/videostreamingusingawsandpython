# API Reference

Interactive OpenAPI/Swagger documentation is available at `/docs` when running the FastAPI server.

## Authentication

- **Admin endpoints**: Require `X-API-Key: <ADMIN_API_KEY>` or `Authorization: Bearer <admin-jwt>`.
- **Playback endpoints**: Accept `Authorization: Bearer <user-jwt>` (or `X-User-Id` in development mode).

## Endpoints

- `POST /api/videos/upload-url` — Validate file metadata and return presigned S3 PUT URL.
- `POST /api/videos/confirm-upload` — Verify S3 object exists and enqueue processing (idempotent).
- `POST /api/videos/{video_id}/process` — Trigger/resume processing (idempotent).
- `POST /api/videos/{video_id}/retry` — Retry a `FAILED` processing job.
- `GET /api/videos` — List videos (`?status=READY&limit=50&offset=0`).
- `GET /api/videos/{video_id}` — Get video metadata, subtitles, and job details.
- `GET /api/videos/{video_id}/status` — Get granular processing status.
- `GET /api/videos/{video_id}/play` — Authorize playback and return CloudFront master playlist URL, WebVTT URLs, and signed cookies.
- `GET /api/videos/{video_id}/subtitles` — List WebVTT subtitle tracks.
- `POST /api/videos/{video_id}/progress` — Save playback position and completion status.
- `GET /api/videos/{video_id}/analytics` — Get processing durations, output storage bytes, and viewer engagement.
