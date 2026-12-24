from __future__ import annotations

from typing import Any

from backend.domain.models import CaseFilter
from backend.repositories.base import Repository


def operational_metrics(repository: Repository) -> dict[str, Any]:
    """Totals come from counters kept in the write transactions, so this stays cheap however many cases exist."""
    counts = repository.counts()
    cases, _ = repository.list_cases(CaseFilter(), 5)
    return {
        "scans": {"total": sum(counts.scans.values()), "byStatus": counts.scans},
        "cases": {"total": sum(counts.cases.values()), "byStatus": counts.cases},
        "decisions": {"total": sum(counts.decisions.values()), "byValue": counts.decisions},
        "recentScans": [
            scan.model_dump(include={"scanId", "status", "stage", "createdAt", "updatedAt"}) for scan in repository.recent_scans(5)
        ],
        "recentCases": [case.model_dump(include={"caseId", "status", "pattern", "score", "createdAt"}) for case in cases],
    }
