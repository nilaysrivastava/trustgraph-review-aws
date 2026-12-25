from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from typing import Any, Protocol

from backend.domain.models import AuditFilter, AuditRecord, CaseFilter, CaseRecord, Decision, ScanRecord

SCORE_BANDS = {"low": (0.0, 0.5), "medium": (0.5, 0.75), "high": (0.75, 1.01)}
TERMINAL = frozenset({"succeeded", "failed"})


class ConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class Claim:
    """The first caller's record for an idempotency key."""

    scan_id: str
    fingerprint: str


@dataclass(frozen=True)
class Counts:
    scans: dict[str, int]
    cases: dict[str, int]
    decisions: dict[str, int]


class Repository(Protocol):
    """Every implementation must pass backend/tests/test_repository_contract.py."""

    workspace: str

    def for_workspace(self, workspace: str) -> Repository:
        """The same storage restricted to one guest's records. An empty name means the staff workspace."""
        ...

    # Large, disposable JSON documents: input, window, analysis.
    def put_document(self, scan_id: str, kind: str, payload: dict[str, Any]) -> None: ...
    def get_document(self, scan_id: str, kind: str) -> dict[str, Any]: ...

    def create_scan(self, scan: ScanRecord) -> None: ...
    def update_scan(self, scan: ScanRecord) -> None:
        """Raise ConflictError if the scan already reached a terminal state."""
        ...

    def get_scan(self, scan_id: str) -> ScanRecord | None: ...
    def recent_scans(self, limit: int) -> list[ScanRecord]: ...

    def create_case(self, case: CaseRecord, audit: AuditRecord) -> bool:
        """Atomically store case, recommendation and audit event. Return False if the case already exists."""
        ...

    def get_case(self, case_id: str) -> CaseRecord | None: ...
    def list_cases(self, filters: CaseFilter, limit: int, cursor: str | None = None) -> tuple[list[CaseRecord], str | None]: ...
    def record_decision(self, case: CaseRecord, decision: Decision, audit: AuditRecord) -> CaseRecord:
        """Atomically store decision, case state and audit event. Raise ConflictError if case.version is stale."""
        ...

    def put_audit(self, record: AuditRecord) -> None: ...
    def list_audit(self, filters: AuditFilter, limit: int, cursor: str | None = None) -> tuple[list[AuditRecord], str | None]: ...

    def claim(self, key: str, claim: Claim, now: int, expires_at: int) -> Claim | None:
        """Return None if this call won the key, otherwise the existing claim."""
        ...

    def extend_claim(self, key: str, expires_at: int) -> None: ...
    def release(self, key: str) -> None: ...
    def take(self, allowance: str, limit: int, expires_at: int) -> bool:
        """Atomically use one unit of an allowance. Return False once `limit` units are gone."""
        ...

    def save_links(self, events: list[dict[str, Any]], expires_at: int) -> None: ...
    def linked_events(self, events: list[dict[str, Any]], now: int, limit: int) -> list[dict[str, Any]]:
        """Past events of other accounts that used any identifier in `events`."""
        ...

    def counts(self) -> Counts: ...


def encode_cursor(sort_key: str) -> str:
    return base64.urlsafe_b64encode(sort_key.encode()).decode()


def decode_cursor(cursor: str | None) -> str | None:
    """A cursor is only the last sort key seen, so a forged one can at worst skip the caller ahead."""
    if not cursor:
        return None
    try:
        return base64.b64decode(cursor, altchars=b"-_", validate=True).decode()
    except (binascii.Error, UnicodeDecodeError) as error:
        raise ValueError("Invalid cursor") from error
