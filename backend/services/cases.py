from __future__ import annotations

from uuid import uuid4

from backend.domain.auth import PermissionDenied
from backend.domain.models import AuditRecord, CaseRecord, Decision, DecisionRequest
from backend.repositories.base import ConflictError, Repository
from backend.shared.clock import utc_now


def decide(repository: Repository, case: CaseRecord, request: DecisionRequest, reviewer_id: str) -> Decision:
    """Record a human decision. Changing an existing one needs a second person, and the first stays in the history."""
    if case.version != request.expectedVersion:
        raise ConflictError("The case changed before this decision was recorded")
    previous = case.decision
    if previous and previous.reviewerId == reviewer_id:
        raise PermissionDenied("A different reviewer must overturn your decision")
    if previous and previous.decision == request.decision:
        raise ConflictError("The case already has this decision")
    decision = Decision(
        decisionId=str(uuid4()),
        caseId=case.caseId,
        createdAt=utc_now(),
        reviewerId=reviewer_id,
        decision=request.decision,
        reason=request.reason,
        version=case.version + 1,
    )
    attributes: dict[str, str | int | float | bool] = {"decisionId": decision.decisionId, "decision": decision.decision.value}
    if previous:
        attributes["overturns"] = previous.decisionId
    audit = AuditRecord(
        auditId=str(uuid4()),
        occurredAt=decision.createdAt,
        eventType="HUMAN_DECISION_OVERTURNED" if previous else "HUMAN_DECISION_RECORDED",
        actorId=reviewer_id,
        caseId=case.caseId,
        scanId=case.scanId,
        attributes=attributes,
    )
    repository.record_decision(case, decision, audit)
    return decision
