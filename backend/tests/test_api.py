"""API behaviour through the real handler. The `call` fixture runs every test on both storage adapters."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import pytest
import yaml

from backend.functions.api.app import MAX_BODY_BYTES, Application
from backend.repositories.base import Repository
from backend.repositories.memory import InMemoryRepository
from backend.services.webhooks import sign
from backend.tests.conftest import ROOT, TOKEN_SECRET, WEBHOOK_SECRET, Call, api_event

REASON = "Reviewed the cited evidence independently."


def mule_ring(accounts: int = 5, prefix: str = "mule", **shared: str) -> dict[str, Any]:
    identifiers = shared or {"vpa": "collector@upi.example", "contact": "+91 98765 43210"}
    events = [
        {
            "eventId": f"{prefix}-{account}-{n}",
            "occurredAt": f"2026-12-01T{10 + account // 12}:{account * 5 % 60 + n:02d}:00Z",
            "accountAlias": f"{prefix}-{account}",
            "amountPaise": 90_000 + account * 7_000 + n * 11_000,
            "currency": "INR",
            "deviceId": f"device-{prefix}-{account}",
            **identifiers,
        }
        for account in range(accounts)
        for n in range(3)
    ]
    return {"source": "test", "events": events}


def open_ring(call: Call) -> str:
    status, scan = call("POST", "/v1/scans", mule_ring())
    assert status == 202 and scan["status"] == "succeeded", scan
    assert len(scan["caseIds"]) == 1
    return str(scan["caseIds"][0])


def test_full_review_flow(call: Call) -> None:
    case_id = open_ring(call)
    _, case = call("GET", f"/v1/cases/{case_id}")
    assert len(case["members"]) == 5, "one ring is one case, not five"
    assert case["evidence"] and case["precedents"] == []
    assert "accountTokens" not in case and "embedding" not in case

    status, decision = call("POST", f"/v1/cases/{case_id}/decision", {"decision": "flag", "reason": REASON, "expectedVersion": 0})
    assert status == 201 and decision["reviewerId"] == "analyst-1"
    _, resolved = call("GET", f"/v1/cases/{case_id}")
    assert resolved["recommendation"] == case["recommendation"], "a human decision never rewrites the recommendation"
    _, audit = call("GET", "/v1/audit", query={"caseId": case_id})
    assert [item["eventType"] for item in audit["items"]] == ["HUMAN_DECISION_RECORDED", "MODEL_RECOMMENDATION_CREATED"]
    _, metrics = call("GET", "/v1/metrics")
    assert metrics["scans"]["byStatus"] == {"succeeded": 1}
    assert metrics["cases"] == {"total": 1, "byStatus": {"resolved": 1}} and metrics["decisions"]["byValue"] == {"flag": 1}


def test_a_decision_is_overturned_only_by_someone_else(call: Call) -> None:
    path = f"/v1/cases/{open_ring(call)}/decision"
    assert call("POST", path, {"decision": "flag", "reason": REASON, "expectedVersion": 0})[0] == 201
    change = {"decision": "clear", "reason": REASON, "expectedVersion": 1}
    assert call("POST", path, change)[0] == 403
    assert call("POST", path, change, user="analyst-2")[0] == 201
    _, audit = call("GET", "/v1/audit", query={"eventType": "HUMAN_DECISION_OVERTURNED"})
    assert audit["items"][0]["actorId"] == "analyst-2" and audit["items"][0]["attributes"]["overturns"]


def test_stale_decision_conflicts(call: Call) -> None:
    path = f"/v1/cases/{open_ring(call)}/decision"
    call("POST", path, {"decision": "flag", "reason": REASON, "expectedVersion": 0})
    status, error = call("POST", path, {"decision": "clear", "reason": REASON, "expectedVersion": 0}, user="analyst-2")
    assert (status, error["code"]) == (409, "CONFLICT")


def test_ring_split_across_two_scans_is_still_found(call: Call) -> None:
    """Two people sharing a phone is ordinary; four is not. Without history, splitting the upload hides the ring."""
    events = mule_ring(4, contact="9876543210")["events"]
    halves = [[event for event in events if event["accountAlias"] in pair] for pair in ({"mule-0", "mule-1"}, {"mule-2", "mule-3"})]
    _, first = call("POST", "/v1/scans", {"source": "test", "events": halves[0]})
    assert first["caseIds"] == []
    _, second = call("POST", "/v1/scans", {"source": "test", "events": halves[1]}, headers={"x-idempotency-key": "other-upload"})
    _, case = call("GET", f"/v1/cases/{second['caseIds'][0]}")
    assert sorted(case["members"]) == ["account-001", "account-002", "history-001", "history-002"]


@pytest.mark.parametrize(
    ("accounts", "shared"),
    [
        (3, {"ip": "203.0.113.10"}),
        (20, {"ip": "203.0.113.10"}),
        (8, {"beneficiaryAlias": "electricity-board"}),
        (2, {"contact": "9876543210"}),
        (4, {"ip": "203.0.113.10", "deviceId": "family-tablet"}),
    ],
    ids=["office-wifi", "carrier-ip", "utility-bill", "couple-sharing-phone", "family-tablet"],
)
def test_everyday_sharing_opens_no_case(call: Call, accounts: int, shared: dict[str, str]) -> None:
    status, scan = call("POST", "/v1/scans", mule_ring(accounts, "person", **shared))
    assert (status, scan["status"], scan["caseIds"]) == (202, "succeeded", [])


def test_largest_scan_with_one_shared_ip_succeeds(call: Call) -> None:
    """500 accounts on one IP would be 124,750 pairs. The scan must still fit DynamoDB's item limit."""
    template = mule_ring(1)["events"][0]
    own = ("accountAlias", "vpa", "contact", "deviceId")
    events = [{**template, "eventId": f"e{n}", "ip": "203.0.113.9", **dict.fromkeys(own, f"person-{n}")} for n in range(500)]
    status, scan = call("POST", "/v1/scans", {"source": "test", "events": events})
    assert (status, scan["status"], len(scan["nodes"]), scan["edges"]) == (202, "succeeded", 500, [])


# Idempotency -------------------------------------------------------------------------------------------------------


def test_scan_retry_returns_the_same_scan_but_a_changed_body_is_rejected(call: Call) -> None:
    _, first = call("POST", "/v1/scans", mule_ring())
    _, again = call("POST", "/v1/scans", mule_ring())
    assert first["scanId"] == again["scanId"]
    status, error = call("POST", "/v1/scans", mule_ring(accounts=4))
    assert (status, error["code"]) == (422, "IDEMPOTENCY_KEY_REUSED")
    _, other_user = call("POST", "/v1/scans", mule_ring(accounts=4), user="analyst-2")
    assert other_user["scanId"] != first["scanId"], "keys are private to one reviewer"


def test_failed_start_can_be_retried_with_the_same_key(repository: Repository) -> None:
    attempts: list[str] = []

    def flaky(_: str, scan_id: str) -> None:
        attempts.append(scan_id)
        if len(attempts) == 1:
            raise RuntimeError("event bus unavailable")

    application = Application(repository, token_secret=b"t", webhook_secret=b"w", start_scan=flaky)
    assert application.handle(api_event("POST", "/v1/scans", mule_ring()))["statusCode"] == 503
    assert application.handle(api_event("POST", "/v1/scans", mule_ring()))["statusCode"] == 202
    assert len(set(attempts)) == 2


def webhook_headers(body: str, event_id: str = "evt-1", at: int | None = None) -> dict[str, str]:
    timestamp = str(int(time.time()) if at is None else at)
    signature = sign(WEBHOOK_SECRET, timestamp=timestamp, event_id=event_id, body=body.encode())
    return {"x-webhook-signature": signature, "x-webhook-timestamp": timestamp, "x-event-id": event_id}


def test_webhook_duplicate_is_acknowledged_not_rejected(call: Call) -> None:
    body = json.dumps(mule_ring())
    status, first = call("POST", "/v1/webhooks/payments", body, headers=webhook_headers(body), user=None)
    assert (status, first["duplicate"]) == (202, False)
    status, second = call("POST", "/v1/webhooks/payments", body, headers=webhook_headers(body), user=None)
    assert (status, second) == (200, {"scanId": first["scanId"], "status": "succeeded", "duplicate": True})


def test_invalid_webhook_body_does_not_burn_the_event_id(call: Call) -> None:
    broken, fixed = '{"source": "test", "events": []}', json.dumps(mule_ring())
    assert call("POST", "/v1/webhooks/payments", broken, headers=webhook_headers(broken), user=None)[0] == 400
    assert call("POST", "/v1/webhooks/payments", fixed, headers=webhook_headers(fixed), user=None)[0] == 202


def test_webhook_rejects_forgery_and_replay(call: Call) -> None:
    body = json.dumps(mule_ring())
    good = webhook_headers(body)
    attacks = [
        {**good, "x-webhook-signature": "0" * 64},
        {**good, "x-webhook-signature": "é"},
        {**good, "x-event-id": "evt-2"},  # captured request replayed under a new ID
        {**good, "x-webhook-timestamp": str(int(good["x-webhook-timestamp"]) + 1)},
        webhook_headers(body, at=int(time.time()) - 301),
        {},
    ]
    for headers in attacks:
        assert call("POST", "/v1/webhooks/payments", body, headers=headers, user=None)[0] == 401
    assert call("POST", "/v1/webhooks/payments", body + " ", headers=good, user=None)[0] == 401


# Access control ----------------------------------------------------------------------------------------------------


def test_roles(call: Call) -> None:
    case_id = open_ring(call)
    writes = [
        ("/v1/scans", mule_ring()),
        (f"/v1/cases/{case_id}/decision", {"decision": "flag", "reason": REASON, "expectedVersion": 0}),
        (f"/v1/cases/{case_id}/chat", {"question": "What is shared?"}),
    ]
    reads = ["/v1/cases", f"/v1/cases/{case_id}", "/v1/audit", "/v1/metrics"]
    for path, body in writes:
        assert call("POST", path, body, user=None)[0] == 401
        assert call("POST", path, body, groups="[auditor]")[0] == 403
        assert call("POST", path, body, groups="")[0] == 403, "a signed-in user without a role gets nothing"
    for path in reads:
        assert call("GET", path, user=None)[0] == 401
        assert call("GET", path, groups="")[0] == 403
        assert call("GET", path, groups="[auditor]")[0] == 200


def test_named_api_gateway_stage_is_removed_from_the_path(call: Call) -> None:
    assert call("GET", "/v1/cases", stage="dev")[0] == 200


# Input validation --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"unexpected": 1},
        {"amountPaise": 1.5},
        {"amountPaise": -1},
        {"currency": "USD"},
        {"occurredAt": "2026-12-01T10:00:00"},
        {"occurredAt": "yesterday"},
        {"accountAlias": ""},
    ],
    ids=str,
)
def test_invalid_event_is_rejected_with_its_location(call: Call, change: dict[str, Any]) -> None:
    payload = mule_ring(1)
    payload["events"][1] |= change
    status, error = call("POST", "/v1/scans", payload)
    assert (status, error["code"]) == (400, "VALIDATION_ERROR")
    assert error["details"][0]["field"].startswith("events.1.")


def test_malformed_requests(call: Call) -> None:
    duplicate = mule_ring(1)
    duplicate["events"][1]["eventId"] = duplicate["events"][0]["eventId"]
    assert call("POST", "/v1/scans", duplicate)[0] == 400
    assert call("POST", "/v1/scans", "{")[0] == 400
    assert call("POST", "/v1/scans", "x" * (MAX_BODY_BYTES + 1))[0] == 400
    assert call("POST", "/v1/scans", mule_ring(), headers={"x-idempotency-key": "short"})[0] == 400
    for query in (
        {"limit": "0"},
        {"limit": "101"},
        {"limit": "-1"},
        {"limit": "x"},
        {"status": "closed"},
        {"dateFrom": "soon"},
        {"cursor": "%"},
    ):
        assert call("GET", "/v1/cases", query=query)[0] == 400, query
    assert call("GET", "/v1/cases/missing")[0] == 404
    assert call("GET", "/v1/scans/missing")[0] == 404
    assert call("DELETE", "/v1/cases")[0] == 404


# Privacy -----------------------------------------------------------------------------------------------------------


def test_raw_identifiers_reach_neither_storage_responses_nor_logs(caplog: pytest.LogCaptureFixture) -> None:
    from backend.services.scans import ScanPipeline
    from backend.tests.conftest import run_analysis

    repository = InMemoryRepository()
    start = lambda _, scan_id: ScanPipeline(repository).run(scan_id, run_analysis)  # noqa: E731
    application = Application(repository, token_secret=TOKEN_SECRET, webhook_secret=WEBHOOK_SECRET, start_scan=start)
    payload = mule_ring()
    secrets = {
        "accountAlias": "asha@bank.example",
        "email": "asha@mail.example",
        "ip": "203.0.113.77",
        "cardFingerprint": "card-4242",
        "contact": "+91 98765 43210",
    }
    payload["events"][0] |= secrets
    with caplog.at_level(logging.DEBUG):
        response = application.handle(api_event("POST", "/v1/scans", payload))
    assert json.loads(response["body"])["status"] == "succeeded"
    stored = f"{repository.documents}{repository.scans}{repository.cases}{repository.audit}{repository.links}"
    for value in secrets.values():
        assert value not in stored and value not in response["body"] and value not in caplog.text


def test_unexpected_error_is_logged_without_its_message(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    repository = InMemoryRepository()
    application = Application(repository, token_secret=b"t", webhook_secret=b"w", start_scan=lambda *_: None)

    def explode(*_: Any) -> None:
        raise RuntimeError("customer asha@bank.example")

    monkeypatch.setattr(repository, "list_cases", explode)
    with caplog.at_level(logging.INFO, logger="trustgraph"):
        response = application.handle(api_event("GET", "/v1/cases"))
    assert response["statusCode"] == 500 and "asha" not in response["body"]
    assert "RuntimeError" in caplog.text and "test_api.py" in caplog.text and "asha" not in caplog.text


def test_responses_match_the_published_schemas(call: Call) -> None:
    """The web client rejects unknown fields, so an undocumented field is a breaking change."""
    schemas = yaml.safe_load((ROOT / "docs" / "openapi.yaml").read_text())["components"]["schemas"]

    def check(name: str, value: dict[str, Any]) -> None:
        properties = schemas[name]["properties"]
        assert value.keys() <= properties.keys(), name
        assert set(schemas[name]["required"]) <= value.keys(), name

    case_id = open_ring(call)
    _, decision = call("POST", f"/v1/cases/{case_id}/decision", {"decision": "flag", "reason": REASON, "expectedVersion": 0})
    _, case = call("GET", f"/v1/cases/{case_id}")
    _, scan = call("GET", f"/v1/scans/{case['scanId']}")
    _, audit = call("GET", "/v1/audit")
    _, metrics = call("GET", "/v1/metrics")
    _, error = call("GET", "/v1/cases/missing")
    del case["precedents"]
    for name, value in {
        "Decision": decision,
        "Case": case,
        "Evidence": case["evidence"][0],
        "Recommendation": case["recommendation"],
        "Scan": scan,
        "Node": scan["nodes"][0],
        "Edge": scan["edges"][0],
        "AuditRecord": audit["items"][0],
        "Metrics": metrics,
        "Error": error,
    }.items():
        check(name, value)
