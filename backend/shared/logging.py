from __future__ import annotations

import json
import logging
import time
import traceback
from typing import Any

from backend.domain.security import redact

LOGGER = logging.getLogger("trustgraph")
LOGGER.setLevel(logging.INFO)


def log(event: str, request_id: str, **fields: Any) -> None:
    LOGGER.info(json.dumps({"event": event, "requestId": request_id, **redact(fields)}, separators=(",", ":")))


def log_failure(event: str, request_id: str, error: BaseException, **fields: Any) -> None:
    """Record what failed and where, but not the message: exception text can quote request data."""
    frames = [
        f"{frame.filename.rsplit('/', 1)[-1]}:{frame.lineno}:{frame.name}" for frame in traceback.extract_tb(error.__traceback__)[-4:]
    ]
    payload = {"event": event, "requestId": request_id, "errorType": type(error).__name__, "at": frames, **redact(fields)}
    LOGGER.error(json.dumps(payload, separators=(",", ":")))


def metric(name: str, value: float, unit: str = "Count") -> None:
    """CloudWatch Embedded Metric Format: one structured log line, no API call on the request path."""
    declaration = {"Namespace": "TrustGraph", "Dimensions": [[]], "Metrics": [{"Name": name, "Unit": unit}]}
    LOGGER.info(json.dumps({"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [declaration]}, name: value}))
