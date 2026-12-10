# AWS Video Stream — AWS-Native Video Streaming Platform

A production-oriented, AWS-native adaptive video streaming platform built with **Python (FastAPI, Boto3, SQLAlchemy, Pydantic)**, **AWS Elemental MediaConvert**, **Amazon Transcribe**, **Amazon S3**, **Amazon CloudFront (OAC + Signed Cookies)**, **AWS Step Functions**, **Amazon SQS**, **Amazon EventBridge**, and **React + TypeScript + HLS.js**.

---

## Key Features

- **Direct-to-S3 Uploads**: Admin-authenticated presigned S3 `PUT` URLs with extension, MIME type, and file size validation.
- **AWS Elemental MediaConvert**: Adaptive HLS packaging (`360p`, `480p`, `720p`, `1080p`) with automatic profile selection (no upscaling of low-resolution sources), keyframe alignment for short clips (including 5-second videos), and thumbnail capture. No FFmpeg or custom transcoding.
- **Amazon Transcribe + WebVTT**: Automatic Speech-to-Text (STT) with word-level timestamps grouped into non-overlapping, punctuation-aware `.vtt` subtitle cues in the video's configured source language.
- **Reliable Processing Orchestration**: SQS + Step Functions + EventBridge + Lambda with idempotent state transitions (`READY` only after both MediaConvert and Transcribe/WebVTT branches complete and S3 outputs are verified), plus admin retry support.
- **Secure CloudFront Delivery**: Private S3 bucket with public access blocked, CloudFront Origin Access Control (OAC), and RSA-signed CloudFront cookies/URLs scoped per video.
- **Admin Dashboard & Responsive HLS Player**: React + `hls.js` player supporting adaptive bitrate (`Auto`) and manual quality switching, playback speed, synchronized WebVTT subtitle tracks, and per-user resume playback progress.

---

## Architecture

```
Admin Dashboard (React)
  ├── POST /api/videos/upload-url      ──► FastAPI Backend ──► Presigned S3 PUT URL
  ├── PUT (direct video upload)        ──► Amazon S3 (videos/{id}/original/source.mp4)
  └── POST /api/videos/confirm-upload  ──► SQS / Step Functions Orchestration
                                             ├── Branch A: AWS Elemental MediaConvert ──► S3 HLS (360p-1080p) + Thumbnails
                                             └── Branch B: Amazon Transcribe (STT)    ──► S3 JSON ──► WebVTT (.vtt)
                                           EventBridge + Finalizer ──► DB Status = READY
Viewer (React + HLS.js)
  └── GET /api/videos/{id}/play        ──► CloudFront Signed Cookies + master.m3u8 + .vtt ──► CloudFront (OAC) ──► S3
```

---

## Project Structure

```
app/
  api/routes/          # FastAPI endpoints (videos, playback, subtitles, analytics)
  core/                # Settings, structured logging, JWT/API-key security
  database/            # SQLAlchemy engine, session, MySQL DDL schema
  models/              # Video, VideoProcessingJob, VideoSubtitle, VideoPlaybackProgress
  schemas/             # Pydantic v2 request/response models
  services/            # S3, MediaConvert, Transcribe, Subtitle (.vtt), CloudFront, Orchestration
  utils/               # Upload validators, WebVTT timestamp formatters
  workers/             # SQS / EventBridge message consumer
frontend/              # React + Vite + TypeScript + HLS.js Admin Dashboard & Player
infrastructure/        # CloudFormation template, least-privilege IAM policy, Lambda handler
postman/               # Postman API collection
tests/                 # Unit and end-to-end integration tests (pytest)
docs/                  # Architecture, setup, API reference, AWS deployment guide
```

---

## Quick Start (Local Development / Mock AWS Mode)

By default, `.env.example` sets `AWS_MOCK_MODE=true` using local disk storage (`.local_s3_mock/`) and SQLite (`aws_video_stream.db`) so you can run and test the entire workflow locally without AWS credentials.

### 1. Backend Server (FastAPI)

```bash
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

- API Base URL: `http://localhost:8000`
- Interactive Swagger Docs: `http://localhost:8000/docs`

### 2. Frontend Server (Admin Dashboard & User Video Player)

Both the **Admin Dashboard** (upload, processing status, retry) and the **User Video Player** (HLS.js adaptive playback + WebVTT subtitles) run on the React + Vite frontend:

```bash
cd frontend
npm install
npm run dev
```

- Frontend URL (Admin & User Playback): `http://localhost:5173`
- Production Build & Preview:
  ```bash
  cd frontend
  npm run build
  npm run preview -- --port 5173
  ```

### 3. Background Worker (Production AWS Mode Only)

When running with `AWS_MOCK_MODE=false` and SQS configured:

```bash
python -m app.workers.processing_worker
```

### 3. Run Tests

```bash
pytest -v
```

---

## Production AWS Deployment

1. Provision S3 (private + OAC), CloudFront + KeyGroup, SQS + DLQ, EventBridge rules, and IAM roles using `infrastructure/cloudformation/template.yaml`.
2. Configure `.env` with `AWS_MOCK_MODE=false`, your `DATABASE_URL` (MySQL 8.0+), `S3_BUCKET_NAME`, `MEDIACONVERT_ROLE_ARN`, `CLOUDFRONT_DOMAIN`, and `CLOUDFRONT_KEY_PAIR_ID`.
3. See [docs/deployment.md](docs/deployment.md) and [docs/architecture.md](docs/architecture.md) for full details and cost estimates.

---

## License

MIT
