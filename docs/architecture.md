# AWS Video Stream — AWS-Native Video Streaming Platform Architecture

## 1. Environment & Repository Inspection

- **Workspace**: `e:\AWS stream` (greenfield repository; initialized with Git).
- **Existing Frameworks**: None. Backend will be built with **Python FastAPI**, **SQLAlchemy 2.x**, **Pydantic v2**, and **Boto3**. Frontend will be built with **React + Vite + TypeScript + HLS.js**.
- **Node.js Backend**: Not required (no existing Node.js backend or mobile app). Node.js `v24.14.0` is used for the frontend toolchain.
- **Python Version**: `3.11.7` detected in environment (code targets Python 3.11+ / 3.12+ compatibility).
- **Database**: MySQL 8.0+ target schema with Alembic migrations; SQLite fallback supported for local development and automated unit/integration tests when MySQL is not running locally.
- **AWS Configuration**: `aws` CLI and `AWS_*` credentials are not configured in this environment. All AWS integrations support a clearly separated `AWS_MOCK_MODE=true` for local development/testing without fabricating production responses, and full Boto3/IAM/Secrets Manager integration for real AWS deployment.

---

## 2. System Architecture Diagram

```mermaid
flowchart TD
    Admin["Admin Dashboard (React)"] -->|"1. POST /api/videos/upload-url"| API["FastAPI Backend"]
    API -->|"2. Presigned PUT URL"| Admin
    Admin -->|"3. Direct Upload (PUT)"| S3Orig["S3 Private Bucket (videos/{id}/original/)"]
    Admin -->|"4. POST /api/videos/confirm-upload"| API
    S3Orig -.->|"S3 Event (Prefix: videos/*/original/)"| SQS["Amazon SQS (Processing Queue + DLQ)"]
    API -->|"5. Enqueue / Start Execution"| SQS
    SQS -->|"6. Trigger"| SFN["AWS Step Functions (Processing State Machine)"]

    subgraph ParallelProcessing["Parallel Processing Branches"]
        direction LR
        SFN -->|"Branch A"| MC["AWS Elemental MediaConvert"]
        MC -->|"HLS 360p-1080p + Thumbnails"| S3HLS["S3 (videos/{id}/hls/, thumbnails/)"]
        MC -->|"Job State Change"| EB["Amazon EventBridge"]
        EB -->|"Callback / Status Update"| API

        SFN -->|"Branch B"| TR["Amazon Transcribe (STT)"]
        TR -->|"Transcription JSON"| S3Meta["S3 (videos/{id}/metadata/transcription.json)"]
        TR -->|"Generate WebVTT"| SubGen["Subtitle Generator (.vtt)"]
        SubGen -->|"Store .vtt"| S3Sub["S3 (videos/{id}/subtitles/{lang}.vtt)"]
    end

    ParallelProcessing -->|"Both Branches Succeeded"| Finalize["Finalize & Verify Outputs"]
    Finalize -->|"STATUS = READY"| DB[("MySQL Database")]

    Viewer["Video Player (React + HLS.js)"] -->|"GET /api/videos/{id}/play"| API
    API -->|"Signed Cookies / Signed URLs"| Viewer
    Viewer -->|"HLS Playlists, Segments & WebVTT"| CF["Amazon CloudFront (OAC)"]
    CF -->|"Origin Access Control"| S3HLS
    CF -->|"Origin Access Control"| S3Sub
```

---

## 3. Required AWS Resources & Estimated Operational Costs

> [!IMPORTANT]
> No AWS resources are deployed automatically. Deployment requires explicit user approval and valid AWS credentials.

| AWS Service | Resource / Role | Purpose | Estimated Cost (POC / Low Volume) |
| :--- | :--- | :--- | :--- |
| **Amazon S3** | 1 Private Bucket (OAC-only, public access blocked) | Stores originals, HLS segments, `.vtt` subtitles, thumbnails, transcription JSON | ~\$0.023 / GB-month (Standard) |
| **AWS Elemental MediaConvert** | On-Demand Queue + Job Template | Transcodes source video to adaptive HLS (360p–1080p) + thumbnails | ~\$0.0075–\$0.015 / minute of output video (SD/HD AVC) |
| **Amazon Transcribe** | Standard Batch Transcription | Speech-to-Text (STT) with word-level timestamps | \$0.024 / minute of audio (first 250k mins/mo) |
| **Amazon CloudFront** | Distribution + OAC + Key Group (Public Key) | Secure HLS & WebVTT delivery via Signed Cookies / Signed URLs | ~\$0.085 / GB data transfer out (1 TB/mo free tier available) |
| **AWS Step Functions** | Standard State Machine | Orchestrates parallel MediaConvert + Transcribe branches & finalization | \$0.025 per 1,000 state transitions |
| **Amazon SQS** | Processing Queue + Dead-Letter Queue (DLQ) | Decoupled job ingestion, buffering, and retry handling | \$0.40 per million requests (1M free/mo) |
| **Amazon EventBridge** | Rule for MediaConvert Job State Change | Captures `COMPLETE` / `ERROR` events from MediaConvert | Free for AWS service events |
| **AWS Lambda** | EventBridge/SQS handler & Step Functions tasks | Lightweight event bridge to backend / status callbacks | \$0.20 per 1M requests (1M free/mo) |
| **AWS IAM** | App Role, MediaConvert Role, Step Functions Role, Lambda Role | Least-privilege service-to-service access | Free |
| **AWS Secrets Manager** | CloudFront Private Key + DB Credentials | Secure secret storage (no keys in code) | \$0.40 / secret / month |
| **Amazon CloudWatch** | Log Groups + Alarms | Centralized logs and failure alerting | ~\$0.50 / GB ingested |
| **Amazon RDS (MySQL)** | `db.t4g.micro` (optional for cloud DB) | Stores videos, jobs, subtitles, playback progress | ~\$12–\$15 / month (or Free Tier eligible) |

---

## 4. Shared API Contracts

All API responses use a consistent JSON envelope or standard FastAPI error schema (`{"detail": "..."}`).

### Endpoints

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/videos/upload-url` | Admin | Validate file metadata (`filename`, `content_type`, `file_size`, `title`, `description`, `source_language`), create `VIDEOS` record (`UPLOADING`), return presigned S3 PUT URL + `video_id`. |
| `POST` | `/api/videos/confirm-upload` | Admin | Verify object exists in S3, transition to `UPLOADED` -> `QUEUED`, enqueue processing (idempotent). |
| `POST` | `/api/videos/{video_id}/process` | Admin | Manually trigger/resume processing if `UPLOADED` or `FAILED` (idempotent). |
| `GET` | `/api/videos` | Public/User | List videos with pagination and status filter. |
| `GET` | `/api/videos/{video_id}` | Public/User | Get full video details, job status, and subtitle tracks. |
| `GET` | `/api/videos/{video_id}/status` | Public/User | Get granular processing status (`processing_status`, `video_status`, `subtitle_status`, `error_message`, `retry_count`). |
| `GET` | `/api/videos/{video_id}/play` | User | Authorize playback (only when `READY`), return CloudFront `master_playlist_url`, subtitle URLs, and CloudFront signed cookies (plus signed URL fallback). |
| `GET` | `/api/videos/{video_id}/subtitles` | User | List available WebVTT subtitle tracks with CloudFront URLs. |
| `POST` | `/api/videos/{video_id}/retry` | Admin | Retry failed processing (`FAILED` -> `QUEUED`), incrementing `retry_count`. |
| `POST` | `/api/videos/{video_id}/progress` | User | Upsert `playback_position` and `completed` flag for `user_id`. |
| `GET` | `/api/videos/{video_id}/analytics` | Admin | Return processing timings, storage metrics, and playback completion stats. |

### Processing States

`UPLOADING` -> `UPLOADED` -> `QUEUED` -> `TRANSCODING` / `TRANSCRIBING` -> `GENERATING_SUBTITLES` -> `FINALIZING` -> `READY` (or `FAILED`).

> **Invariant**: `processing_status` becomes `READY` **only** when both `video_status == "COMPLETED"` and `subtitle_status == "COMPLETED"` and all required S3 outputs (`master.m3u8` + `.vtt` if speech present) are verified.

---

## 5. Multi-Agent Task Breakdown & File Ownership

1. **MAIN AGENT – ARCHITECT**: Repo setup, shared contracts, `app/main.py`, `app/core/*`, `app/database/*`, integration & final verification.
2. **AGENT 1 – AWS INFRASTRUCTURE**: `infrastructure/iam/*`, `infrastructure/cloudformation/*`, `infrastructure/lambda/*`, `docs/deployment.md`.
3. **AGENT 2 – PYTHON BACKEND**: `app/models/*`, `app/schemas/*`, `app/api/routes/*`, `app/services/s3_service.py`, `app/services/cloudfront_service.py`, `app/services/processing_service.py`, `app/workers/*`.
4. **AGENT 3 – VIDEO & SUBTITLE PIPELINE**: `app/services/mediaconvert_service.py`, `app/services/transcribe_service.py`, `app/services/subtitle_service.py`, `app/utils/timestamps.py`.
5. **AGENT 4 – FRONTEND & TESTING**: `frontend/*` (React Admin Dashboard + HLS.js Video Player), `tests/unit/*`, `tests/integration/*`, `postman/*`.

---

## 6. 8-Phase Implementation Plan

1. **Phase 1**: Repository inspection, architecture, shared contracts, project skeleton.
2. **Phase 2**: Core config, security, MySQL/SQLAlchemy models, S3 service & upload APIs.
3. **Phase 3**: AWS Elemental MediaConvert service (adaptive HLS 360p–1080p, no upscaling, short-video handling).
4. **Phase 4**: Amazon Transcribe integration & WebVTT subtitle generator.
5. **Phase 5**: Processing orchestration (SQS, Step Functions, EventBridge, idempotent state machine, retry API).
6. **Phase 6**: CloudFront OAC, signed cookies/URLs, playback authorization API.
7. **Phase 7**: React Admin Dashboard & responsive HLS.js Video Player with synchronized WebVTT subtitles.
8. **Phase 8**: Comprehensive unit & integration test suite, Postman collection, and final documentation.
