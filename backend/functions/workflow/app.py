from __future__ import annotations

import json
import os
from typing import Any

import boto3

from backend.repositories.aws import AwsRepository
from backend.services.scans import ScanService


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Perform lightweight workflow stages around the container inference invocation."""
    del context
    stage = str(event.get("stage", "validate"))
    detail = event.get("detail", event)
    scan_id = detail.get("scanId")
    if not scan_id:
        raise ValueError("scanId is required")
    if stage == "validate":
        object_key = detail.get("objectKey")
        if not object_key:
            raise ValueError("objectKey is required")
        body = boto3.client("s3").get_object(Bucket=os.environ["ARTIFACT_BUCKET"], Key=object_key)["Body"].read()
        payload = json.loads(body)
        events = payload.get("events", [])
        if not isinstance(events, list) or not 1 <= len(events) <= 500:
            raise ValueError("Sanitized input is invalid")
        return {"scanId": scan_id, "events": events, "completedStage": stage}
    if stage == "finalize scan":
        repository = AwsRepository(os.environ["TABLE_NAME"], os.environ["ARTIFACT_BUCKET"])
        service = ScanService(repository, b"unused-at-this-stage")
        result = service.process(scan_id, list(event["events"]), predictions=list(event["predictions"]))
        return {"scanId": scan_id, "status": result.status}
    if stage == "failure":
        repository = AwsRepository(os.environ["TABLE_NAME"], os.environ["ARTIFACT_BUCKET"])
        scan = repository.get_scan(scan_id)
        if scan:
            repository.put_scan(
                scan.model_copy(update={"status": "failed", "safeError": "The scan could not be completed.", "stage": "failed"})
            )
        return {"scanId": scan_id, "status": "failed"}
    return {**event, "completedStage": stage}
