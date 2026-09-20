from __future__ import annotations

import json
from typing import Any


def json_response(status_code: int, body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    headers = {
        "content-type": "application/json",
        "cache-control": "no-store",
    }
    if request_id:
        headers["x-request-id"] = request_id
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(body, separators=(",", ":"), default=str),
    }


def error_response(
    status_code: int, code: str, message: str, request_id: str, details: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message, "requestId": request_id}
    if details:
        body["details"] = details
    return json_response(status_code, body, request_id)
