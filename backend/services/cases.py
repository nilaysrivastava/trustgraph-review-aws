from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from backend.domain.models import AuditRecord, Decision, DecisionRequest
from backend.repositories.base import Repository


def now() -> str:
    return datetime.now(UTC).isoformat()


def decide(repository: Repository, case_id: str, request: DecisionRequest, reviewer_id: str) -> Decision:
    created_at = now()
    decision = Decision(
        decisionId=str(uuid4()),
        caseId=case_id,
        createdAt=created_at,
        reviewerId=reviewer_id,
        decision=request.decision,
        reason=request.reason,
        version=request.expectedVersion + 1,
    )
    repository.put_decision(case_id, decision, request.expectedVersion)
    repository.put_audit(
        AuditRecord(
            auditId=str(uuid4()),
            occurredAt=created_at,
            eventType="HUMAN_DECISION_RECORDED",
            actorId=reviewer_id,
            caseId=case_id,
            attributes={"decisionId": decision.decisionId, "decision": decision.decision.value},
        )
    )
    return decision
