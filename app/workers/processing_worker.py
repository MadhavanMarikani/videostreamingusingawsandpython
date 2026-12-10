"""SQS / Event worker for asynchronous video processing."""

import json
import time
from typing import Any, Dict

import boto3

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger, log_event
from app.database.connection import SessionLocal
from app.models.video import Video
from app.services.processing_service import ProcessingService

logger = get_logger(__name__)


def process_message_payload(payload: Dict[str, Any]) -> None:
    """Process a single SQS or EventBridge payload."""
    db = SessionLocal()
    try:
        service = ProcessingService()
        detail_type = payload.get("detail-type")
        if detail_type == "MediaConvert Job State Change":
            detail = payload.get("detail", {})
            video_id = detail.get("userMetadata", {}).get("video_id")
            if video_id:
                service.handle_mediaconvert_event(
                    db=db,
                    video_id=video_id,
                    job_id=detail.get("jobId", ""),
                    mc_status=detail.get("status", ""),
                    error_message=detail.get("errorMessage"),
                )
            return

        video_id = payload.get("video_id")
        if not video_id:
            return
        video = db.query(Video).filter(Video.id == video_id).first()
        if video:
            service.enqueue_or_start(db, video)
    finally:
        db.close()


def run_sqs_worker_loop(poll_wait_seconds: int = 10) -> None:
    """Long-polling SQS worker loop for production deployments."""
    configure_logging()
    settings = get_settings()
    if not settings.sqs_processing_queue_url:
        raise RuntimeError("SQS_PROCESSING_QUEUE_URL is not configured.")

    sqs = boto3.client("sqs", region_name=settings.aws_region)
    log_event(logger, 20, "sqs_worker_started", queue=settings.sqs_processing_queue_url)

    while True:
        resp = sqs.receive_message(
            QueueUrl=settings.sqs_processing_queue_url,
            MaxNumberOfMessages=5,
            WaitTimeSeconds=poll_wait_seconds,
        )
        for msg in resp.get("Messages", []):
            try:
                body = json.loads(msg["Body"])
                process_message_payload(body)
                sqs.delete_message(
                    QueueUrl=settings.sqs_processing_queue_url,
                    ReceiptHandle=msg["ReceiptHandle"],
                )
            except Exception:
                logger.exception("Failed processing SQS messageId=%s", msg.get("MessageId"))
                time.sleep(1)


if __name__ == "__main__":
    run_sqs_worker_loop()
