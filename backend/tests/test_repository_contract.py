"""Behaviour both storage adapters must share. Each test runs against memory and against emulated DynamoDB and S3."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from backend.domain.models import (
    AuditFilter,
    AuditRecord,
    CaseFilter,
    CaseRecord,
    Decision,
    DecisionValue,
    Evidence,
    Recommendation,
    ScanRecord,
)
from backend.repositories.aws import AwsRepository
from backend.repositories.base import Claim, ConflictError, Repository
from backend.repositories.memory import InMemoryRepository


def make_audit(when: str = "2026-12-01T00:00:00.000000+00:00", **changes: Any) -> AuditRecord:
    return AuditRecord(**{"auditId": str(uuid4()), "occurredAt": when, "eventType": "TEST", "actorId": "system", **changes})


def make_case(number: int = 0, **changes: Any) -> CaseRecord:
    case_id, created = str(uuid4()), f"2026-12-01T00:00:{number:02d}.000000+00:00"
    evidence = Evidence(
        evidenceId="e1", claim="3 accounts share a card.", sourceType="t", attributes={"accounts": 3, "rate": 0.5, "on": True}
    )
    recommendation = Recommendation(
        recommendationId="r", caseId=case_id, createdAt=created, modelVersion="m", score=1.0, recommendation="review", evidenceIds=["e1"]
    )
    fields: dict[str, Any] = {
        "caseId": case_id,
        "scanId": "scan",
        "accountTokens": ["k1_a", "k1_b"],
        "accountAlias": f"account-{number:03d}",
        "members": ["account-000", "account-001"],
        "status": "open",
        "detection": "known_pattern",
        "pattern": "card_ring",
        "score": 0.9,
        "createdAt": created,
        "embedding": [1.0, -0.25],
        "evidence": [evidence],
        "recommendation": recommendation,
    }
    return CaseRecord(**{**fields, **changes})


def make_decision(case: CaseRecord, value: DecisionValue = DecisionValue.FLAG) -> Decision:
    return Decision(
        decisionId=str(uuid4()),
        caseId=case.caseId,
        createdAt="2026-12-02T00:00:00.000000+00:00",
        reviewerId="analyst-1",
        decision=value,
        reason="Reviewed the evidence.",
        version=case.version + 1,
    )


def make_scan(**changes: Any) -> ScanRecord:
    now = "2026-12-01T00:00:00.000000+00:00"
    return ScanRecord(
        **{"scanId": str(uuid4()), "status": "queued", "createdAt": now, "updatedAt": now, "source": "test", "stage": "queued", **changes}
    )


def test_case_round_trips_exactly(repository: Repository) -> None:
    case = make_case()
    assert repository.create_case(case, make_audit()) is True
    assert repository.get_case(case.caseId) == case
    assert repository.get_case("missing") is None


def test_creating_the_same_case_twice_changes_nothing(repository: Repository) -> None:
    case = make_case()
    repository.create_case(case, make_audit(caseId=case.caseId))
    assert repository.create_case(case, make_audit(caseId=case.caseId)) is False
    assert repository.counts().cases == {"open": 1}
    assert len(repository.list_audit(AuditFilter(caseId=case.caseId), 10)[0]) == 1


def test_decision_is_atomic_and_guards_against_stale_versions(repository: Repository) -> None:
    case = make_case()
    repository.create_case(case, make_audit())
    decided = repository.record_decision(case, make_decision(case), make_audit(caseId=case.caseId))
    assert repository.get_case(case.caseId) == decided
    assert (decided.status, decided.version) == ("resolved", 1)
    with pytest.raises(ConflictError):
        repository.record_decision(case, make_decision(case, DecisionValue.CLEAR), make_audit(caseId=case.caseId))
    # The losing write leaves no trace: neither an audit event nor a changed counter.
    assert len(repository.list_audit(AuditFilter(caseId=case.caseId), 10)[0]) == 1
    assert repository.counts().decisions == {"flag": 1}
    assert repository.counts().cases == {"resolved": 1}


def test_overturned_decision_moves_the_counters(repository: Repository) -> None:
    case = make_case()
    repository.create_case(case, make_audit())
    decided = repository.record_decision(case, make_decision(case), make_audit())
    repository.record_decision(decided, make_decision(decided, DecisionValue.CLEAR), make_audit())
    assert repository.counts().decisions == {"clear": 1}


def test_filtered_pages_are_full_and_cover_everything_once(repository: Repository) -> None:
    """The old adapter applied the page limit before the filter, so pages came back short or empty."""
    wanted = {make.caseId: make for make in (make_case(n) for n in range(0, 30, 3))}
    for n in range(30):
        case = next((c for c in wanted.values() if c.accountAlias == f"account-{n:03d}"), None) or make_case(n, pattern="device_ring")
        repository.create_case(case, make_audit())
    seen: list[str] = []
    cursor: str | None = None
    sizes = []
    while True:
        page, cursor = repository.list_cases(CaseFilter(pattern="card_ring"), 4, cursor)
        sizes.append(len(page))
        seen += [case.caseId for case in page]
        if not cursor:
            break
    assert sizes == [4, 4, 2]
    assert len(seen) == len(set(seen)) and set(seen) == set(wanted)


def test_listing_without_status_merges_open_and_resolved_newest_first(repository: Repository) -> None:
    cases = [make_case(n) for n in range(6)]
    for case in cases:
        repository.create_case(case, make_audit())
    for case in cases[::2]:
        repository.record_decision(case, make_decision(case), make_audit())
    first, cursor = repository.list_cases(CaseFilter(), 4)
    second, end = repository.list_cases(CaseFilter(), 4, cursor)
    assert [case.accountAlias for case in first + second] == [f"account-{n:03d}" for n in reversed(range(6))]
    assert end is None


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"status": "resolved"}, 0),
        ({"scoreBand": "high"}, 3),
        ({"scoreBand": "low"}, 0),
        ({"search": "ACCOUNT-001"}, 1),
        ({"dateFrom": "2026-12-01T00:00:01.000000"}, 2),
        ({"dateTo": "2026-12-01T00:00:01.999999"}, 2),
        ({"dateFrom": "2026-12-05T00:00:00.000000"}, 0),
    ],
)
def test_case_filters(repository: Repository, filters: dict[str, Any], expected: int) -> None:
    for n in range(3):
        repository.create_case(make_case(n), make_audit())
    assert len(repository.list_cases(CaseFilter(**filters), 10)[0]) == expected


def test_audit_spans_months_and_filters(repository: Repository) -> None:
    for month in (8, 10, 11, 12):
        repository.put_audit(make_audit(f"2026-{month:02d}-15T00:00:00.000000+00:00", actorId=f"actor-{month}"))
    first, cursor = repository.list_audit(AuditFilter(), 3)
    second, end = repository.list_audit(AuditFilter(), 3, cursor)
    assert [item.actorId for item in first + second] == ["actor-12", "actor-11", "actor-10", "actor-8"] and end is None
    assert [item.actorId for item in repository.list_audit(AuditFilter(actorId="actor-8"), 3)[0]] == ["actor-8"]
    window = AuditFilter(dateFrom="2026-10-01T00:00:00.000000", dateTo="2026-11-30T23:59:59.999999")
    assert [item.actorId for item in repository.list_audit(window, 9)[0]] == ["actor-11", "actor-10"]


@pytest.mark.parametrize("cursor", ["not base64!", "/w=="])
def test_bad_cursor_is_a_client_error(repository: Repository, cursor: str) -> None:
    with pytest.raises(ValueError, match="Invalid cursor"):
        repository.list_cases(CaseFilter(), 5, cursor)


def test_finished_scan_cannot_be_reopened(repository: Repository) -> None:
    scan = make_scan()
    repository.create_scan(scan)
    with pytest.raises(ConflictError):
        repository.create_scan(scan)
    done = scan.model_copy(update={"status": "succeeded", "nodes": [{"id": "a"}], "edges": [{"source": "a"}]})
    repository.update_scan(done)
    assert repository.get_scan(scan.scanId) == done
    with pytest.raises(ConflictError):
        repository.update_scan(scan.model_copy(update={"status": "running"}))
    assert repository.counts().scans == {"succeeded": 1}


def test_claim_is_exclusive_expires_and_can_be_released(repository: Repository) -> None:
    first, second = Claim("scan-1", "f1"), Claim("scan-2", "f2")
    assert repository.claim("key", first, now=100, expires_at=160) is None
    assert repository.claim("key", second, now=120, expires_at=180) == first
    assert repository.claim("key", second, now=160, expires_at=220) is None  # expired, although TTL has not deleted it
    repository.extend_claim("key", 900)
    assert repository.claim("key", first, now=500, expires_at=560) == second
    repository.release("key")
    assert repository.claim("key", first, now=500, expires_at=560) is None


def test_only_one_of_many_concurrent_claims_wins(repository: Repository) -> None:
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda n: repository.claim("key", Claim(f"scan-{n}", "f"), 100, 200), range(8)))
    assert results.count(None) == 1
    assert len({claim.scan_id for claim in results if claim}) == 1


def test_an_allowance_runs_out_exactly_at_its_limit(repository: Repository) -> None:
    assert [repository.take("scans", 3, expires_at=100) for _ in range(5)] == [True, True, True, False, False]
    assert repository.take("other", 1, expires_at=100) is True
    assert repository.take("none", 0, expires_at=100) is False


def test_an_allowance_holds_under_concurrency() -> None:
    """In memory only: moto does not lock items. On real DynamoDB, 5 runs of 20 parallel calls each granted exactly 3."""
    repository = InMemoryRepository()
    with ThreadPoolExecutor(8) as pool:
        granted = list(pool.map(lambda _: repository.take("scans", 3, expires_at=100), range(50)))
    assert granted.count(True) == 3


def test_history_returns_other_accounts_until_it_expires(repository: Repository) -> None:
    def event(number: int, **tokens: str) -> dict[str, Any]:
        return {"eventId": f"e{number}", "accountToken": f"a{number}", "amountPaise": 5, "occurredAt": "2026-12-01T00:00:00Z", **tokens}

    repository.save_links([event(1, cardToken="c"), event(2, cardToken="c", ipToken="i"), event(3, cardToken="z")], expires_at=1_000)
    probe = [event(9, cardToken="c", ipToken="i")]
    assert [item["eventId"] for item in repository.linked_events(probe, now=500, limit=10)] == ["e1", "e2"]
    assert repository.linked_events(probe, now=500, limit=10)[0] == event(1, cardToken="c")
    assert repository.linked_events(probe, now=1_000, limit=10) == []
    # The same field value under another relation is a different identifier.
    assert repository.linked_events([event(9, deviceToken="c")], now=500, limit=10) == []


def test_throttling_is_not_mistaken_for_a_conflict(aws: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Treating every ClientError as "already exists" silently dropped webhooks whenever DynamoDB throttled."""
    repository = AwsRepository("test-table", "test-bucket")

    def throttled(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "slow down"}}, "PutItem")

    monkeypatch.setattr(repository.table, "put_item", throttled)
    monkeypatch.setattr(repository.client, "transact_write_items", throttled)
    with pytest.raises(ClientError):
        repository.claim("key", Claim("s", "f"), 1, 2)
    with pytest.raises(ClientError):
        repository.create_case(make_case(), make_audit())


def test_transaction_contention_is_retried(aws: None, monkeypatch: pytest.MonkeyPatch) -> None:
    repository = AwsRepository("test-table", "test-bucket")
    real, attempts = repository.client.transact_write_items, []

    def contended(**arguments: Any) -> Any:
        attempts.append(1)
        if len(attempts) < 3:
            body = {
                "Error": {"Code": "TransactionCanceledException", "Message": ""},
                "CancellationReasons": [{"Code": "TransactionConflict"}],
            }
            raise ClientError(body, "TransactWriteItems")  # type: ignore[arg-type]
        return real(**arguments)

    monkeypatch.setattr(repository.client, "transact_write_items", contended)
    assert repository.create_case(make_case(), make_audit()) is True
    assert len(attempts) == 3
