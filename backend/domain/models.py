from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PaymentEvent(StrictModel):
    eventId: str = Field(min_length=1, max_length=128)
    occurredAt: AwareDatetime
    accountAlias: str = Field(min_length=1, max_length=256)
    amountPaise: int = Field(ge=0, le=1_000_000_000)
    currency: Literal["INR"]
    email: str | None = Field(default=None, max_length=320)
    contact: str | None = Field(default=None, max_length=64)
    deviceId: str | None = Field(default=None, max_length=256)
    cardFingerprint: str | None = Field(default=None, max_length=256)
    ip: str | None = Field(default=None, max_length=64)
    vpa: str | None = Field(default=None, max_length=256)
    beneficiaryAlias: str | None = Field(default=None, max_length=256)


class ScanRequest(StrictModel):
    source: str = Field(min_length=1, max_length=64)
    events: list[PaymentEvent] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def event_ids_unique(self) -> ScanRequest:
        if len({event.eventId for event in self.events}) != len(self.events):
            raise ValueError("eventId values must be unique within one request")
        return self


class DecisionValue(str, Enum):
    FLAG = "flag"
    CLEAR = "clear"


class DecisionRequest(StrictModel):
    decision: DecisionValue
    reason: str = Field(min_length=10, max_length=2000)
    expectedVersion: int = Field(ge=0)

    @field_validator("reason")
    @classmethod
    def reason_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Reason must not be blank")
        return value.strip()


class ChatRequest(StrictModel):
    question: str = Field(min_length=1, max_length=1000)


class Evidence(StrictModel):
    evidenceId: str
    claim: str
    sourceType: str
    attributes: dict[str, str | int | float | bool] = Field(max_length=12)


class Recommendation(StrictModel):
    recommendationId: str
    caseId: str
    createdAt: str
    modelVersion: str
    score: float = Field(ge=0, le=1)
    recommendation: Literal["review", "no_review"]
    evidenceIds: list[str]


class Decision(StrictModel):
    decisionId: str
    caseId: str
    createdAt: str
    reviewerId: str
    decision: DecisionValue
    reason: str
    version: int


class CaseRecord(StrictModel):
    caseId: str
    scanId: str
    accountTokens: list[str] = Field(min_length=1)
    accountAlias: str
    members: list[str] = Field(min_length=1)
    status: Literal["open", "resolved"]
    detection: Literal["known_pattern", "novel_structure"]
    pattern: str
    score: float
    createdAt: str
    version: int = 0
    embedding: list[float] = Field(min_length=1, max_length=64)
    evidence: list[Evidence]
    recommendation: Recommendation
    decision: Decision | None = None


class ScanRecord(StrictModel):
    scanId: str
    status: Literal["queued", "running", "succeeded", "failed"]
    createdAt: str
    updatedAt: str
    source: str
    stage: str
    safeError: str | None = None
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    linksOmitted: int = 0
    caseIds: list[str] = Field(default_factory=list)


class AuditRecord(StrictModel):
    auditId: str
    occurredAt: str
    eventType: str
    actorId: str
    caseId: str | None = None
    scanId: str | None = None
    attributes: dict[str, str | int | float | bool] = Field(default_factory=dict)


class CaseFilter(StrictModel):
    status: Literal["open", "resolved"] | None = None
    pattern: str | None = Field(default=None, max_length=64)
    scoreBand: Literal["low", "medium", "high"] | None = None
    dateFrom: str | None = None
    dateTo: str | None = None
    search: str | None = Field(default=None, max_length=128)


class AuditFilter(StrictModel):
    caseId: str | None = Field(default=None, max_length=128)
    actorId: str | None = Field(default=None, max_length=128)
    eventType: str | None = Field(default=None, max_length=64)
    dateFrom: str | None = None
    dateTo: str | None = None


class ErrorBody(StrictModel):
    code: str
    message: str
    requestId: str
    details: list[dict[str, str]] | None = None
