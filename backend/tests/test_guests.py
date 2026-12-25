"""Guest workspaces: anyone may open one, so nothing in a request may reach another workspace or run up the bill."""

from __future__ import annotations

import json
from typing import Any

import pytest

from backend.domain.auth import GUEST_SECONDS, AuthenticationError, guest_key, guest_principal, open_guest_session
from backend.functions.api import app as api_module
from backend.functions.api.app import Application
from backend.repositories.base import Repository
from backend.services.scans import ScanPipeline
from backend.tests.conftest import Call, api_event, run_analysis
from backend.tests.test_api import REASON, mule_ring

KEY = guest_key(b"test-token-key")


def open_session(call: Call) -> list[dict[str, Any]]:
    """Options that make a call as the first or the second reviewer of a new workspace."""
    status, session = call("POST", "/v1/guest/session", user=None)
    assert status == 201
    return [{"user": None, "headers": {"authorization": f"Bearer {reviewer['token']}"}} for reviewer in session["reviewers"]]


def scan_as(call: Call, guest: dict[str, Any]) -> dict[str, Any]:
    status, scan = call("POST", "/v1/guest/scans", mule_ring(), **guest)
    assert status == 202, scan
    return scan


def test_a_guest_can_use_every_feature(call: Call) -> None:
    first, second = open_session(call)
    case_id = scan_as(call, first)["caseIds"][0]
    decision = f"/v1/guest/cases/{case_id}/decision"
    assert call("POST", f"/v1/guest/cases/{case_id}/chat", {"question": "What is shared?"}, **first)[1]["evidenceIds"]
    assert call("POST", decision, {"decision": "flag", "reason": REASON, "expectedVersion": 0}, **first)[0] == 201
    change = {"decision": "clear", "reason": REASON, "expectedVersion": 1}
    assert call("POST", decision, change, **first)[0] == 403, "guests follow the two-person rule too"
    assert call("POST", decision, change, **second)[1]["reviewerId"] == "guest-reviewer-2"
    _, audit = call("GET", "/v1/guest/audit", **first)
    assert [item["eventType"] for item in audit["items"]][:2] == ["HUMAN_DECISION_OVERTURNED", "HUMAN_DECISION_RECORDED"]
    assert call("GET", "/v1/guest/metrics", **first)[1]["decisions"] == {"total": 1, "byValue": {"clear": 1}}


def test_guests_see_neither_each_other_nor_staff(call: Call) -> None:
    _, staff_scan = call("POST", "/v1/scans", mule_ring())
    alice, bob = open_session(call)[0], open_session(call)[0]
    alice_scan = scan_as(call, alice)
    for scan in (staff_scan, alice_scan):
        case_id = scan["caseIds"][0]
        decision = {"decision": "flag", "reason": REASON, "expectedVersion": 0}
        assert call("GET", f"/v1/guest/scans/{scan['scanId']}", **bob)[0] == 404
        assert call("GET", f"/v1/guest/cases/{case_id}", **bob)[0] == 404
        assert call("POST", f"/v1/guest/cases/{case_id}/decision", decision, **bob)[0] == 404
        assert call("POST", f"/v1/guest/cases/{case_id}/chat", {"question": "What is shared?"}, **bob)[0] == 404
        assert call("GET", "/v1/guest/audit", query={"caseId": case_id}, **bob)[1]["items"] == []
    assert call("GET", "/v1/guest/cases", **bob)[1]["items"] == []
    assert call("GET", "/v1/guest/metrics", **bob)[1]["scans"]["total"] == 0
    # Nor does staff data change when guests work: same accounts, same idempotency key, separate records.
    assert alice_scan["scanId"] != staff_scan["scanId"]
    assert call("GET", "/v1/metrics")[1]["scans"]["total"] == 1
    assert call("GET", f"/v1/cases/{alice_scan['caseIds'][0]}")[0] == 404


def test_identifier_history_does_not_cross_workspaces(call: Call) -> None:
    """Half a ring uploaded by one guest must not turn another guest's half into a case."""
    events = mule_ring(4, contact="9876543210")["events"]
    halves = [[event for event in events if event["accountAlias"] in pair] for pair in ({"mule-0", "mule-1"}, {"mule-2", "mule-3"})]
    for half in halves:
        _, scan = call("POST", "/v1/guest/scans", {"source": "test", "events": half}, **open_session(call)[0])
        assert scan["caseIds"] == [] and len(scan["nodes"]) == 2


def test_guest_tokens_and_staff_claims_are_not_interchangeable(call: Call) -> None:
    guest = open_session(call)[0]
    assert call("GET", "/v1/cases", **guest)[0] == 401, "a guest token opens no staff route"
    assert call("GET", "/v1/guest/cases")[0] == 401, "staff claims open no guest route"
    assert call("GET", "/v1/guest/../cases", **guest)[0] == 404
    assert call("GET", "/v1/guest/webhooks/payments", **guest)[0] == 404


def test_forged_and_expired_tokens_are_rejected() -> None:
    session = open_guest_session(KEY, now=1_800_000_000)
    token = session["reviewers"][0]["token"]
    kind, workspace, reviewer, expires, signature = token.split(".")
    assert guest_principal(f"Bearer {token}", KEY, 1_800_000_000).workspace == workspace
    assert session["expiresAt"] == int(expires) == 1_800_000_000 + GUEST_SECONDS
    forged = [
        "",
        token,
        f"Bearer {kind}.{'0' * 32}.{reviewer}.{expires}.{signature}",
        f"Bearer {kind}.{workspace}.2.{expires}.{signature}",
        f"Bearer {kind}.{workspace}.{reviewer}.{int(expires) + 1}.{signature}",
        f"Bearer {kind}.{workspace}.{reviewer}.{expires}.{'0' * 64}",
        f"Bearer {token}\n",
    ]
    for authorization in forged:
        with pytest.raises(AuthenticationError):
            guest_principal(authorization, KEY, 1_800_000_000)
    with pytest.raises(AuthenticationError):
        guest_principal(f"Bearer {token}", guest_key(b"another secret"), 1_800_000_000)
    with pytest.raises(AuthenticationError):
        guest_principal(f"Bearer {token}", KEY, int(expires))


def test_scans_are_capped_per_guest_and_per_day(repository: Repository, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "GUEST_SCANS_PER_WORKSPACE", 2)
    started: list[str] = []
    application = Application(
        repository,
        token_secret=b"t",
        webhook_secret=b"w",
        start_scan=lambda workspace, _: started.append(workspace),
        guest_scans_per_day=3,
    )

    def scan(token: str, key: str) -> int:
        headers = {"authorization": f"Bearer {token}", "x-idempotency-key": key}
        return int(application.handle(api_event("POST", "/v1/guest/scans", mule_ring(1), user=None, headers=headers))["statusCode"])

    first, second = (open_guest_session(application.guest_key, now=4_000_000_000)["reviewers"][0]["token"] for _ in range(2))
    assert [scan(first, f"request-{n}") for n in (1, 1, 2, 3)] == [202, 202, 202, 429], "a retry of the same request costs nothing"
    assert [scan(second, f"request-{n}") for n in (1, 2)] == [202, 429], "the shared daily cap"
    assert len(started) == 3
    staff = application.handle(api_event("POST", "/v1/scans", mule_ring(1)))
    assert staff["statusCode"] == 202, "guests cannot use up the staff's scans"


def test_guests_never_reach_the_language_model(repository: Repository) -> None:
    class Model:
        def converse(self, **_: Any) -> dict[str, Any]:
            raise AssertionError("a guest spent model tokens")

    application = Application(
        repository,
        token_secret=b"t",
        webhook_secret=b"w",
        start_scan=lambda workspace, scan_id: ScanPipeline(repository.for_workspace(workspace)).run(scan_id, run_analysis),
        chat_client=Model(),
        chat_model_id="model",
    )

    def call(*arguments: Any, **options: Any) -> tuple[int, dict[str, Any]]:
        response = application.handle(api_event(*arguments, **options))
        return int(response["statusCode"]), json.loads(response["body"])

    guest = open_session(call)[0]
    case_id = scan_as(call, guest)["caseIds"][0]
    status, reply = call("POST", f"/v1/guest/cases/{case_id}/chat", {"question": "What is shared?"}, **guest)
    assert (status, reply["source"]) == (200, "deterministic_fallback")
