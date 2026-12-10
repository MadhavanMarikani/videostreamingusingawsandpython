"""AWS Lambda handler bridging EventBridge MediaConvert & S3/SQS events."""

import json
from typing import Any, Dict

from app.workers.processing_worker import process_message_payload


def lambda_handler(event: Dict[str, Any], _context: Any) -> Dict[str, Any]:
    """Process SQS batch records or direct EventBridge events."""
    records = event.get("Records")
    if records:
        for record in records:
            body = json.loads(record["body"])
            # Ignore S3 output events to prevent recursive triggers
            if "Records" in body and any(
                "/hls/" in r.get("s3", {}).get("object", {}).get("key", "")
                or "/subtitles/" in r.get("s3", {}).get("object", {}).get("key", "")
                for r in body["Records"]
            ):
                continue
            process_message_payload(body)
        return {"statusCode": 200, "processed": len(records)}

    process_message_payload(event)
    return {"statusCode": 200, "processed": 1}
