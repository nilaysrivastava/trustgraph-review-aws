from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import time
from typing import Any

from backend.domain.models import DecisionRequest
from backend.domain.security import sanitize_event, tokenize
from backend.functions.api.app import Application
from backend.repositories.base import ConflictError
from backend.services.cases import decide
from backend.services.chat import EVIDENCE_UNAVAILABLE, answer
from backend.services.precedents import precedents
from backend.services.scans import ScanService
from backend.services.webhooks import WebhookError, verify_and_claim
from backend.tests.conftest import api_event


def body(response: dict[str, Any]) -> dict[str, Any]:
    return json.loads(response["body"])


def test_valid_scan_returns_only_opaque_graph(application: Any, repository: Any, sample_payload: dict[str, Any]) -> None:
    response = application.handle(api_event("POST", "/v1/scans", sample_payload))
    result = body(response)
    assert response["statusCode"] == 202
    assert result["status"] == "succeeded"
    serialized = json.dumps(result)
    assert "acct-alpha" not in serialized and "device-shared-01" not in serialized
    assert result["nodes"] and result["edges"]
    stored = json.dumps(repository.inputs)
    assert "acct-alpha" not in stored and "203.0.113.10" not in stored


def test_no_pattern_scan_succeeds_without_case(application: Any) -> None:
    payload = {
        "source": "synthetic-demo",
        "events": [
            {
                "eventId": "one",
                "occurredAt": "2026-01-01T00:00:00Z",
                "accountAlias": "only",
                "amountPaise": 10,
                "currency": "INR",
                "deviceId": "unique",
            }
        ],
    }
    result = body(application.handle(api_event("POST", "/v1/scans", payload)))
    assert result["status"] == "succeeded"
    assert result["nodes"][0]["pattern"] == "normal"


def test_malformed_oversized_and_unauthorized_requests(application: Any) -> None:
    malformed = application.handle(api_event("POST", "/v1/scans", "{"))
    assert malformed["statusCode"] == 400 and body(malformed)["code"] == "VALIDATION_ERROR"
    oversized = application.handle(api_event("POST", "/v1/scans", "x" * (256 * 1024 + 1)))
    assert oversized["statusCode"] == 400
    unauthorized = application.handle(api_event("GET", "/v1/cases", authenticated=False))
    assert unauthorized["statusCode"] == 401


def test_webhook_signature_replay_and_duplicate(repository: Any) -> None:
    raw = b'{"source":"synthetic-demo","events":[]}'
    timestamp = str(int(time.time()))
    signature = hmac.new(b"secret", timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    try:
        verify_and_claim(repository, body=raw, signature="bad", timestamp=timestamp, event_id="evt-1", secret=b"secret")
        raise AssertionError("invalid signature accepted")
    except WebhookError:
        pass
    verify_and_claim(repository, body=raw, signature=signature, timestamp=timestamp, event_id="evt-1", secret=b"secret")
    try:
        verify_and_claim(repository, body=raw, signature=signature, timestamp=timestamp, event_id="evt-1", secret=b"secret")
        raise AssertionError("duplicate accepted")
    except WebhookError:
        pass
    try:
        verify_and_claim(repository, body=raw, signature=signature, timestamp="1", event_id="evt-2", secret=b"secret")
        raise AssertionError("replay accepted")
    except WebhookError:
        pass


def test_tokenization_and_log_redaction(application: Any, caplog: Any) -> None:
    sanitized = sanitize_event(
        {"accountAlias": " Person@Example.com ", "email": "Person@Example.com", "ip": "203.0.113.8", "amountPaise": 1}, b"key"
    )
    assert sanitized["accountToken"] == tokenize("person@example.com", b"key")
    assert "email" not in sanitized and "ip" not in sanitized
    with caplog.at_level(logging.INFO, logger="trustgraph"):
        application.handle(
            api_event(
                "POST",
                "/v1/scans",
                {
                    "source": "synthetic-demo",
                    "events": [
                        {
                            "eventId": "log-check",
                            "occurredAt": "2026-01-01T00:00:00Z",
                            "accountAlias": "Person@Example.com",
                            "amountPaise": 1,
                            "currency": "INR",
                            "ip": "203.0.113.8",
                        }
                    ],
                },
                headers={"x-request-id": "request-safe", "x-idempotency-key": "log-redaction-proof"},
            )
        )
    assert "Person@Example.com" not in caplog.text and "203.0.113.8" not in caplog.text
    assert "request-safe" in caplog.text


def test_partial_workflow_failure_is_safe(repository: Any, sample_payload: dict[str, Any]) -> None:
    service = ScanService(repository, b"key")
    from backend.domain.models import ScanRequest

    request = ScanRequest.model_validate_json(json.dumps(sample_payload))
    scan, sanitized = service.create(request)
    failed = service.process(scan.scanId, sanitized, fail_at="project graph")
    assert failed.status == "failed" and failed.safeError == "The scan could not be completed."
    assert "injected" not in failed.safeError


class FailedEventBridge:
    def put_events(self, **kwargs: Any) -> dict[str, int]:
        return {"FailedEntryCount": 1}


def test_eventbridge_dispatch_failure_is_persisted(repository: Any, sample_payload: dict[str, Any]) -> None:
    application = Application(
        repository,
        token_secret=b"token-key",
        webhook_secret=b"webhook-key",
        event_client=FailedEventBridge(),
        event_bus_name="test-bus",
        auto_process=False,
    )
    response = application.handle(api_event("POST", "/v1/scans", sample_payload))
    result = body(response)
    assert response["statusCode"] == 202
    assert result["status"] == "failed"
    assert result["stage"] == "dispatch failed"
    assert result["safeError"] == "The scan could not be started."


def test_case_pagination_filter_conflict_and_recommendation_preservation(
    application: Any, repository: Any, sample_payload: dict[str, Any]
) -> None:
    application.handle(api_event("POST", "/v1/scans", sample_payload))
    first = body(application.handle(api_event("GET", "/v1/cases", query={"limit": "1", "status": "open"})))
    assert len(first["items"]) == 1
    if first["nextCursor"]:
        second = body(
            application.handle(api_event("GET", "/v1/cases", query={"limit": "1", "status": "open", "cursor": first["nextCursor"]}))
        )
        assert second["items"][0]["caseId"] != first["items"][0]["caseId"]
    case = repository.all_cases()[0]
    original = case.recommendation.model_dump()
    request = DecisionRequest.model_validate_json('{"decision":"clear","reason":"Reviewed structural evidence.","expectedVersion":0}')
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def write() -> None:
        barrier.wait()
        try:
            decide(repository, case.caseId, request, "reviewer")
            outcomes.append("ok")
        except ConflictError:
            outcomes.append("conflict")

    threads = [threading.Thread(target=write) for _ in range(2)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(outcomes) == ["conflict", "ok"]
    assert repository.get_case(case.caseId).recommendation.model_dump() == original


def test_precedent_provenance(application: Any, repository: Any, sample_payload: dict[str, Any]) -> None:
    application.handle(api_event("POST", "/v1/scans", sample_payload))
    cases = repository.all_cases()
    request = DecisionRequest.model_validate_json('{"decision":"flag","reason":"Evidence was independently reviewed.","expectedVersion":0}')
    decide(repository, cases[0].caseId, request, "reviewer")
    result = precedents(repository, cases[1])
    assert result and result[0]["provenance"]["source"] == "resolved_case_embedding"
    assert result[0]["decision"] == "flag"


class GoodBedrock:
    def __init__(self) -> None:
        self.prompt = ""

    def converse(self, **kwargs: Any) -> dict[str, Any]:
        self.prompt = kwargs["messages"][0]["content"][0]["text"]
        evidence_id = json.loads(self.prompt)["evidence"][0]["evidenceId"]
        return {
            "output": {"message": {"content": [{"text": json.dumps({"answer": "The degree is supported.", "evidenceIds": [evidence_id]})}]}}
        }


class SlowBedrock:
    def converse(self, **kwargs: Any) -> dict[str, Any]:
        raise TimeoutError


def test_bedrock_supported_unsupported_timeout_and_bounded_prompt(
    application: Any, repository: Any, sample_payload: dict[str, Any]
) -> None:
    application.handle(api_event("POST", "/v1/scans", sample_payload))
    case = repository.all_cases()[0]
    client = GoodBedrock()
    supported = answer(
        client, "model", case, "What does the degree evidence show for Person@example.com, device-secret, +91-9999999999, 8.8.8.8?"
    )
    assert supported["source"] == "bedrock" and supported["evidenceIds"]
    assert "acct-alpha" not in client.prompt and case.accountToken not in client.prompt
    assert "Person@example.com" not in client.prompt and "device-secret" not in client.prompt
    assert "+91-9999999999" not in client.prompt and "8.8.8.8" not in client.prompt
    unsupported = answer(client, "model", case, "What is the customer's home address?")
    assert unsupported["answer"] == EVIDENCE_UNAVAILABLE
    timed_out = answer(SlowBedrock(), "model", case, "What does the degree evidence show?")
    assert timed_out["source"] == "deterministic_fallback"


def test_operational_metrics_derive_from_records(application: Any, sample_payload: dict[str, Any]) -> None:
    before = body(application.handle(api_event("GET", "/v1/metrics")))
    application.handle(api_event("POST", "/v1/scans", sample_payload))
    after = body(application.handle(api_event("GET", "/v1/metrics")))
    assert after["scans"]["total"] == before["scans"]["total"] + 1
    assert after["recentScans"][0]["scanId"]
    assert after["recentCases"]


def test_frontend_filters_and_public_response_boundaries(application: Any, repository: Any, sample_payload: dict[str, Any]) -> None:
    scan_response = body(application.handle(api_event("POST", "/v1/scans", sample_payload)))
    assert "objectKey" not in scan_response
    assert {node["status"] for node in scan_response["nodes"]} <= {"normal", "review", "high_risk"}

    cases = repository.all_cases()
    assert cases
    public_case = body(application.handle(api_event("GET", f"/v1/cases/{cases[0].caseId}")))
    assert "accountToken" not in public_case and "embedding" not in public_case

    score_band = "high" if cases[0].score >= 0.75 else "medium" if cases[0].score >= 0.5 else "low"
    filtered = body(
        application.handle(
            api_event(
                "GET",
                "/v1/cases",
                query={"scoreBand": score_band, "pattern": cases[0].pattern, "search": cases[0].accountAlias},
            )
        )
    )
    assert any(item["caseId"] == cases[0].caseId for item in filtered["items"])
    assert all("accountToken" not in item and "embedding" not in item for item in filtered["items"])
    same_day = body(
        application.handle(api_event("GET", "/v1/cases", query={"dateFrom": cases[0].createdAt[:10], "dateTo": cases[0].createdAt[:10]}))
    )
    assert any(item["caseId"] == cases[0].caseId for item in same_day["items"])
    invalid_date = application.handle(api_event("GET", "/v1/cases", query={"dateFrom": "not-a-date"}))
    assert invalid_date["statusCode"] == 400

    audit = body(
        application.handle(
            api_event(
                "GET",
                "/v1/audit",
                query={"actorId": "system", "eventType": "MODEL_RECOMMENDATION_CREATED"},
            )
        )
    )
    assert audit["items"]
    assert all(item["actorId"] == "system" for item in audit["items"])
    assert all(item["eventType"] == "MODEL_RECOMMENDATION_CREATED" for item in audit["items"])
