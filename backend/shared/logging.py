from __future__ import annotations

import json
import logging
from typing import Any

from backend.domain.security import redact

LOGGER = logging.getLogger("trustgraph")
LOGGER.setLevel(logging.INFO)


def log(event: str, request_id: str, **fields: Any) -> None:
    LOGGER.info(json.dumps({"event": event, "requestId": request_id, **redact(fields)}, separators=(",", ":")))
