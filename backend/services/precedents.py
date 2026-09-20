from __future__ import annotations

import math
from typing import Any

from backend.domain.models import CaseRecord
from backend.repositories.base import Repository


def cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


def precedents(repository: Repository, case: CaseRecord, limit: int = 3) -> list[dict[str, Any]]:
    candidates = repository.list_resolved_cases(case.caseId, 25)
    ranked = sorted(candidates, key=lambda item: cosine(case.embedding, item.embedding), reverse=True)
    return [
        {
            "caseId": item.caseId,
            "similarity": cosine(case.embedding, item.embedding),
            "decision": item.decision.decision.value if item.decision else None,
            "reason": item.decision.reason if item.decision else None,
            "provenance": {"source": "resolved_case_embedding", "modelVersion": item.recommendation.modelVersion},
        }
        for item in ranked[:limit]
    ]
