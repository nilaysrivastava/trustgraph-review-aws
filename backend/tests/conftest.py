from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from backend.functions.api.app import Application
from backend.repositories.memory import InMemoryRepository


@pytest.fixture
def sample_payload() -> dict[str, Any]:
    path = Path(__file__).parents[2] / "sample-data" / "synthetic-payments.json"
    return json.loads(path.read_text())


@pytest.fixture
def repository() -> InMemoryRepository:
    return InMemoryRepository()


@pytest.fixture
def application(repository: InMemoryRepository) -> Application:
    return Application(repository, token_secret=b"test-token-key", webhook_secret=b"test-webhook-key")


def api_event(
    method: str,
    path: str,
    body: Any = None,
    query: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    authenticated: bool = True,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "rawPath": path,
        "requestContext": {"http": {"method": method}, "authorizer": {"jwt": {"claims": {"sub": "reviewer-test"}}}},
        "headers": {"x-idempotency-key": "test-scan-request-0001", **(headers or {})}
        if method == "POST" and path == "/v1/scans"
        else headers or {},
        "queryStringParameters": query,
    }
    if not authenticated:
        event["requestContext"]["authorizer"] = {}
    if body is not None:
        event["body"] = body if isinstance(body, str) else json.dumps(body)
    return event
