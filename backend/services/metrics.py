from __future__ import annotations

from collections import Counter
from typing import Any

from backend.repositories.base import Repository


def operational_metrics(repository: Repository) -> dict[str, Any]:
    scans = repository.all_scans()
    cases = repository.all_cases()
    recent_scans = sorted(scans, key=lambda scan: scan.createdAt, reverse=True)[:5]
    recent_cases = sorted(cases, key=lambda case: case.createdAt, reverse=True)[:5]
    return {
        "scans": {"total": len(scans), "byStatus": dict(Counter(scan.status for scan in scans))},
        "cases": {"total": len(cases), "byStatus": dict(Counter(case.status for case in cases))},
        "decisions": {
            "total": sum(case.decision is not None for case in cases),
            "byValue": dict(Counter(case.decision.decision.value for case in cases if case.decision)),
        },
        "recentScans": [
            {
                "scanId": scan.scanId,
                "status": scan.status,
                "stage": scan.stage,
                "createdAt": scan.createdAt,
                "updatedAt": scan.updatedAt,
            }
            for scan in recent_scans
        ],
        "recentCases": [
            {
                "caseId": case.caseId,
                "status": case.status,
                "pattern": case.pattern,
                "score": case.score,
                "createdAt": case.createdAt,
            }
            for case in recent_cases
        ],
    }
