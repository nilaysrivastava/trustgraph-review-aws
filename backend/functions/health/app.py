from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

from backend.shared.http import json_response


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del event, context
    return json_response(
        200,
        {
            "status": "ok",
            "service": "trustgraph-api",
            "stage": os.getenv("APP_STAGE", "local"),
            "version": os.getenv("APP_VERSION", "dev"),
            "timestamp": datetime.now(UTC).isoformat(),
        },
    )
