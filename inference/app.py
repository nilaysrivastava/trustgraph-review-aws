from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from model_pipeline.online import OnlineInference

_model = OnlineInference(Path(os.getenv("MODEL_BUNDLE_PATH", "/var/task/model_pipeline/artifacts/v1")))


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    events = event.get("events")
    if not isinstance(events, list) or not 1 <= len(events) <= 500:
        raise ValueError("A bounded sanitized event list is required")
    return {"modelVersion": _model.bundle.state["modelVersion"], "predictions": _model.predict(events)}
