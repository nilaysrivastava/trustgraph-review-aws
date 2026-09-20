from __future__ import annotations

import base64
import json
import threading
from copy import deepcopy
from typing import Any

from backend.domain.models import AuditRecord, CaseRecord, Decision, ScanRecord
from backend.repositories.base import ConflictError


def _cursor(index: int) -> str:
    return base64.urlsafe_b64encode(json.dumps({"offset": index}).encode()).decode()


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        value = int(data["offset"])
        if value < 0:
            raise ValueError
        return value
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid cursor") from error


class InMemoryRepository:
    def __init__(self) -> None:
        self.scans: dict[str, ScanRecord] = {}
        self.cases: dict[str, CaseRecord] = {}
        self.audit: list[AuditRecord] = []
        self.inputs: dict[str, dict[str, Any]] = {}
        self.idempotency: dict[str, int] = {}
        self.scan_requests: dict[str, tuple[str, int]] = {}
        self._lock = threading.Lock()

    def put_sanitized_input(self, scan_id: str, payload: dict[str, Any]) -> str:
        self.inputs[scan_id] = deepcopy(payload)
        return f"memory://sanitized-inputs/{scan_id}.json"

    def put_scan(self, scan: ScanRecord) -> None:
        self.scans[scan.scanId] = ScanRecord.model_validate(scan.model_dump())

    def get_scan(self, scan_id: str) -> ScanRecord | None:
        scan = self.scans.get(scan_id)
        return ScanRecord.model_validate(scan.model_dump()) if scan else None

    def put_case(self, case: CaseRecord) -> None:
        if case.caseId in self.cases:
            raise ConflictError("Case already exists")
        self.cases[case.caseId] = CaseRecord.model_validate(case.model_dump())

    def get_case(self, case_id: str) -> CaseRecord | None:
        case = self.cases.get(case_id)
        return CaseRecord.model_validate(case.model_dump()) if case else None

    def list_cases(
        self,
        limit: int,
        cursor: str | None,
        status: str | None,
        pattern: str | None,
        score_band: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        search: str | None = None,
    ) -> tuple[list[CaseRecord], str | None]:
        records = sorted(self.cases.values(), key=lambda case: (case.createdAt, case.caseId), reverse=True)
        records = [case for case in records if (not status or case.status == status) and (not pattern or case.pattern == pattern)]
        if score_band:
            records = [case for case in records if _in_score_band(case.score, score_band)]
        if date_from:
            records = [case for case in records if case.createdAt >= date_from]
        if date_to:
            records = [case for case in records if case.createdAt <= date_to]
        if search:
            needle = search.casefold()
            records = [case for case in records if needle in case.caseId.casefold() or needle in case.accountAlias.casefold()]
        start = _offset(cursor)
        page = records[start : start + limit]
        next_cursor = _cursor(start + limit) if start + limit < len(records) else None
        return [CaseRecord.model_validate(item.model_dump()) for item in page], next_cursor

    def put_decision(self, case_id: str, decision: Decision, expected_version: int) -> CaseRecord:
        with self._lock:
            case = self.cases.get(case_id)
            if case is None:
                raise KeyError(case_id)
            if case.version != expected_version or case.decision is not None:
                raise ConflictError("The case changed before this decision was recorded")
            updated = case.model_copy(update={"decision": decision, "status": "resolved", "version": case.version + 1})
            self.cases[case_id] = updated
            return CaseRecord.model_validate(updated.model_dump())

    def put_audit(self, record: AuditRecord) -> None:
        if any(item.auditId == record.auditId for item in self.audit):
            raise ConflictError("Audit event already exists")
        self.audit.append(AuditRecord.model_validate(record.model_dump()))

    def list_audit(
        self,
        limit: int,
        cursor: str | None,
        case_id: str | None,
        actor_id: str | None = None,
        event_type: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> tuple[list[AuditRecord], str | None]:
        records = sorted(self.audit, key=lambda item: (item.occurredAt, item.auditId), reverse=True)
        if case_id:
            records = [record for record in records if record.caseId == case_id]
        if actor_id:
            records = [record for record in records if record.actorId == actor_id]
        if event_type:
            records = [record for record in records if record.eventType == event_type]
        if date_from:
            records = [record for record in records if record.occurredAt >= date_from]
        if date_to:
            records = [record for record in records if record.occurredAt <= date_to]
        start = _offset(cursor)
        page = records[start : start + limit]
        return page, _cursor(start + limit) if start + limit < len(records) else None

    def claim_idempotency(self, event_id: str, expires_at: int) -> bool:
        with self._lock:
            if event_id in self.idempotency:
                return False
            self.idempotency[event_id] = expires_at
            return True

    def claim_scan_request(self, request_key: str, scan_id: str, expires_at: int) -> str:
        with self._lock:
            existing = self.scan_requests.get(request_key)
            if existing:
                return existing[0]
            self.scan_requests[request_key] = (scan_id, expires_at)
            return scan_id

    def list_resolved_cases(self, exclude_case_id: str, limit: int) -> list[CaseRecord]:
        return [
            CaseRecord.model_validate(case.model_dump())
            for case in sorted(self.cases.values(), key=lambda item: item.createdAt, reverse=True)
            if case.caseId != exclude_case_id and case.status == "resolved"
        ][:limit]

    def all_scans(self) -> list[ScanRecord]:
        return [ScanRecord.model_validate(scan.model_dump()) for scan in self.scans.values()]

    def all_cases(self) -> list[CaseRecord]:
        return [CaseRecord.model_validate(case.model_dump()) for case in self.cases.values()]


def _in_score_band(score: float, band: str) -> bool:
    if band == "low":
        return score < 0.5
    if band == "medium":
        return 0.5 <= score < 0.75
    return score >= 0.75
