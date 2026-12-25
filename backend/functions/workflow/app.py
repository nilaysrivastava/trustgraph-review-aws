from __future__ import annotations

import os
from functools import cache
from typing import Any

from backend.repositories.aws import AwsRepository
from backend.services.scans import ScanPipeline


@cache
def _repository() -> AwsRepository:
    return AwsRepository(os.environ["TABLE_NAME"], os.environ["ARTIFACT_BUCKET"])


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """One Step Functions task. Errors propagate so the state machine can retry or record the failure."""
    del context
    scan_id, workspace, step = str(event["scanId"]), str(event["workspace"]), event["step"]
    pipeline = ScanPipeline(_repository().for_workspace(workspace))
    if step == "prepare":
        pipeline.prepare(scan_id)
    elif step == "finalize":
        pipeline.finalize(scan_id)
    elif step == "fail":
        pipeline.fail(scan_id)
    else:
        raise ValueError(f"Unknown step {step}")
    return {"scanId": scan_id, "workspace": workspace}
