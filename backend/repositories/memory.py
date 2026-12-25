from __future__ import annotations

import copy
import threading
from collections import Counter
from typing import Any

from backend.domain.models import AuditFilter, AuditRecord, CaseFilter, CaseRecord, Decision, ScanRecord
from backend.repositories.base import SCORE_BANDS, TERMINAL, Claim, ConflictError, Counts, decode_cursor, encode_cursor
from model_pipeline.contract import PAIR_LINK_CAP, RELATIONS


class InMemoryRepository:
    """Thread-safe adapter for tests and the local server. State is lost on restart."""

    def __init__(self, workspace: str = "") -> None:
        self.workspace = workspace
        self.workspaces: dict[str, InMemoryRepository] = {}
        self.taken: Counter[str] = Counter()
        self.documents: dict[tuple[str, str], dict[str, Any]] = {}
        self.scans: dict[str, ScanRecord] = {}
        self.cases: dict[str, CaseRecord] = {}
        self.audit: list[AuditRecord] = []
        self.claims: dict[str, tuple[Claim, int]] = {}
        self.links: dict[tuple[str, str], dict[str, tuple[dict[str, Any], int]]] = {}
        self._lock = threading.RLock()

    def for_workspace(self, workspace: str) -> InMemoryRepository:
        if workspace == self.workspace:
            return self
        with self._lock:
            return self.workspaces.setdefault(workspace, InMemoryRepository(workspace))

    def put_document(self, scan_id: str, kind: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self.documents[(scan_id, kind)] = copy.deepcopy(payload)

    def get_document(self, scan_id: str, kind: str) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self.documents[(scan_id, kind)])

    def create_scan(self, scan: ScanRecord) -> None:
        with self._lock:
            if scan.scanId in self.scans:
                raise ConflictError("Scan already exists")
            self.scans[scan.scanId] = scan.model_copy(deep=True)

    def update_scan(self, scan: ScanRecord) -> None:
        with self._lock:
            current = self.scans.get(scan.scanId)
            if current is None or current.status in TERMINAL:
                raise ConflictError("The scan is already finished")
            self.scans[scan.scanId] = scan.model_copy(deep=True)

    def get_scan(self, scan_id: str) -> ScanRecord | None:
        with self._lock:
            scan = self.scans.get(scan_id)
            return scan.model_copy(deep=True) if scan else None

    def recent_scans(self, limit: int) -> list[ScanRecord]:
        with self._lock:
            return sorted(self.scans.values(), key=lambda scan: scan.createdAt, reverse=True)[:limit]

    def create_case(self, case: CaseRecord, audit: AuditRecord) -> bool:
        with self._lock:
            if case.caseId in self.cases:
                return False
            self.cases[case.caseId] = case.model_copy(deep=True)
            self.audit.append(audit)
            return True

    def get_case(self, case_id: str) -> CaseRecord | None:
        with self._lock:
            case = self.cases.get(case_id)
            return case.model_copy(deep=True) if case else None

    def list_cases(self, filters: CaseFilter, limit: int, cursor: str | None = None) -> tuple[list[CaseRecord], str | None]:
        with self._lock:
            rows = {f"{case.createdAt}#{case.caseId}": case for case in self.cases.values() if _matches(case, filters)}
        keys, next_cursor = _page(list(rows), limit, cursor)
        return [rows[key].model_copy(deep=True) for key in keys], next_cursor

    def record_decision(self, case: CaseRecord, decision: Decision, audit: AuditRecord) -> CaseRecord:
        with self._lock:
            current = self.cases[case.caseId]
            if current.version != case.version:
                raise ConflictError("The case changed before this decision was recorded")
            updated = current.model_copy(update={"decision": decision, "status": "resolved", "version": current.version + 1})
            self.cases[case.caseId] = updated
            self.audit.append(audit)
            return updated.model_copy(deep=True)

    def put_audit(self, record: AuditRecord) -> None:
        with self._lock:
            self.audit.append(record)

    def list_audit(self, filters: AuditFilter, limit: int, cursor: str | None = None) -> tuple[list[AuditRecord], str | None]:
        with self._lock:
            rows = {
                f"{item.occurredAt}#{item.auditId}": item
                for item in self.audit
                if filters.caseId in (None, item.caseId)
                and filters.actorId in (None, item.actorId)
                and filters.eventType in (None, item.eventType)
                and _in_window(item.occurredAt, filters.dateFrom, filters.dateTo)
            }
        keys, next_cursor = _page(list(rows), limit, cursor)
        return [rows[key] for key in keys], next_cursor

    def claim(self, key: str, claim: Claim, now: int, expires_at: int) -> Claim | None:
        with self._lock:
            existing = self.claims.get(key)
            if existing and existing[1] > now:
                return existing[0]
            self.claims[key] = (claim, expires_at)
            return None

    def extend_claim(self, key: str, expires_at: int) -> None:
        with self._lock:
            self.claims[key] = (self.claims[key][0], expires_at)

    def release(self, key: str) -> None:
        with self._lock:
            self.claims.pop(key, None)

    def take(self, allowance: str, limit: int, expires_at: int) -> bool:
        with self._lock:
            if self.taken[allowance] >= limit:
                return False
            self.taken[allowance] += 1
            return True

    def save_links(self, events: list[dict[str, Any]], expires_at: int) -> None:
        with self._lock:
            for event in events:
                for relation in RELATIONS:
                    if token := event.get(f"{relation}Token"):
                        self.links.setdefault((relation, token), {})[event["accountToken"]] = (copy.deepcopy(event), expires_at)

    def linked_events(self, events: list[dict[str, Any]], now: int, limit: int) -> list[dict[str, Any]]:
        known = {event["eventId"] for event in events}
        found: dict[str, dict[str, Any]] = {}
        with self._lock:
            for relation, token in sorted({(r, e[f"{r}Token"]) for e in events for r in RELATIONS if e.get(f"{r}Token")}):
                for event, expires_at in list(self.links.get((relation, token), {}).values())[: PAIR_LINK_CAP[relation]]:
                    if expires_at > now and event["eventId"] not in known:
                        found[event["eventId"]] = copy.deepcopy(event)
        return [found[key] for key in sorted(found)][:limit]

    def counts(self) -> Counts:
        with self._lock:
            return Counts(
                scans=dict(Counter(scan.status for scan in self.scans.values())),
                cases=dict(Counter(case.status for case in self.cases.values())),
                decisions=dict(Counter(case.decision.decision.value for case in self.cases.values() if case.decision)),
            )


def _in_window(value: str, start: str | None, end: str | None) -> bool:
    return (not start or value >= start) and (not end or value <= end)


def _matches(case: CaseRecord, filters: CaseFilter) -> bool:
    low, high = SCORE_BANDS[filters.scoreBand] if filters.scoreBand else (0.0, 1.01)
    needle = (filters.search or "").lower()
    return (
        filters.status in (None, case.status)
        and filters.pattern in (None, case.pattern)
        and low <= case.score < high
        and _in_window(case.createdAt, filters.dateFrom, filters.dateTo)
        and (needle in case.caseId or needle in case.accountAlias)
    )


def _page(keys: list[str], limit: int, cursor: str | None) -> tuple[list[str], str | None]:
    after = decode_cursor(cursor)
    ordered = [key for key in sorted(keys, reverse=True) if after is None or key < after]
    page = ordered[:limit]
    return page, encode_cursor(page[-1]) if len(ordered) > limit else None
