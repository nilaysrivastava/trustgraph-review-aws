from __future__ import annotations

import math
from typing import Any

from backend.domain.models import CaseFilter, CaseRecord
from backend.repositories.base import Repository

CANDIDATES = 100
MIN_SIMILARITY = 0.5


def cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=True))
    norms = math.sqrt(sum(value * value for value in left)) * math.sqrt(sum(value * value for value in right))
    return numerator / norms if norms else 0.0


def precedents(repository: Repository, case: CaseRecord, limit: int = 3) -> list[dict[str, Any]]:
    """Most similar recently decided cases.

    Embeddings are standardised features. On raw features the payment amount (in paise) dwarfs everything else and
    every pair of cases looks 100% similar.
    """
    candidates, _ = repository.list_cases(CaseFilter(status="resolved"), CANDIDATES)
    comparable = [
        (cosine(case.embedding, item.embedding), item)
        for item in candidates
        if item.caseId != case.caseId and item.recommendation.modelVersion == case.recommendation.modelVersion
    ]
    ranked = sorted((pair for pair in comparable if pair[0] >= MIN_SIMILARITY), key=lambda pair: pair[0], reverse=True)
    return [
        {
            "caseId": item.caseId,
            "similarity": similarity,
            "decision": item.decision.decision.value if item.decision else None,
            "reason": item.decision.reason if item.decision else None,
            "provenance": {"source": "resolved_case_embedding", "modelVersion": item.recommendation.modelVersion},
        }
        for similarity, item in ranked[:limit]
    ]
