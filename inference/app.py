from __future__ import annotations

import os
from functools import cache
from typing import Any

from backend.repositories.aws import AwsRepository
from backend.services.scans import ScanPipeline
from model_pipeline.analysis import analyze
from model_pipeline.serving import RiskModel

# Loaded once per container, during Lambda's init phase.
_model = RiskModel()


@cache
def _repository() -> AwsRepository:
    return AwsRepository(os.environ["TABLE_NAME"], os.environ["ARTIFACT_BUCKET"])


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    scan_id, workspace = str(event["scanId"]), str(event["workspace"])
    pipeline = ScanPipeline(_repository().for_workspace(workspace))
    pipeline.score(scan_id, lambda events, history: analyze(_model, events, history))
    return {"scanId": scan_id, "workspace": workspace}
