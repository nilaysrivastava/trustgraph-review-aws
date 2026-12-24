from __future__ import annotations

import os
from functools import cache
from typing import Any

from backend.repositories.aws import AwsRepository
from backend.services.scans import ScanPipeline


@cache
def _pipeline() -> ScanPipeline:
    return ScanPipeline(AwsRepository(os.environ["TABLE_NAME"], os.environ["ARTIFACT_BUCKET"]))


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """One Step Functions task. Errors propagate so the state machine can retry or record the failure."""
    del context
    scan_id, step = str(event["scanId"]), event["step"]
    if step == "prepare":
        _pipeline().prepare(scan_id)
    elif step == "finalize":
        _pipeline().finalize(scan_id)
    elif step == "fail":
        _pipeline().fail(scan_id)
    else:
        raise ValueError(f"Unknown step {step}")
    return {"scanId": scan_id}
