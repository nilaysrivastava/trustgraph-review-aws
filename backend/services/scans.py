from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from backend.domain.models import AuditRecord, CaseRecord, Evidence, Recommendation, ScanRecord, ScanRequest
from backend.domain.security import sanitize_event
from backend.repositories.base import TERMINAL, ConflictError, Repository
from backend.shared.clock import utc_now
from backend.shared.logging import log_failure, metric

STAGES = ("queued", "link history", "score graph", "open cases", "done")
HISTORY_DAYS = 30
MAX_HISTORY_EVENTS = 1_500
Analyzer = Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]


class ScanPipeline:
    """The scan lifecycle: create -> prepare -> score -> finalize.

    Each step reads and writes stored documents and passes only the scan ID on, so steps can be retried and the
    orchestrator never carries payment data. Every step is idempotent because EventBridge and Step Functions
    Express both deliver at least once.
    """

    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    def create(self, request: ScanRequest, scan_id: str, token_secret: bytes) -> ScanRecord:
        now = utc_now()
        scan = ScanRecord(scanId=scan_id, status="queued", createdAt=now, updatedAt=now, source=request.source, stage="queued")
        events = [sanitize_event(event.model_dump(mode="json", exclude_none=True), token_secret) for event in request.events]
        self.repository.put_document(scan_id, "input", {"events": events})
        self.repository.create_scan(scan)
        return scan

    def prepare(self, scan_id: str) -> None:
        """Attach earlier payments by other accounts that share an identifier, so a ring split over days is still one ring."""
        self._advance(scan_id, "link history")
        events = self.repository.get_document(scan_id, "input")["events"]
        history = self.repository.linked_events(events, int(time.time()), MAX_HISTORY_EVENTS)
        self.repository.put_document(scan_id, "window", {"events": events, "history": history})
        self._advance(scan_id, "score graph")

    def score(self, scan_id: str, analyze: Analyzer) -> None:
        window = self.repository.get_document(scan_id, "window")
        self.repository.put_document(scan_id, "analysis", analyze(window["events"], window["history"]))

    def finalize(self, scan_id: str) -> ScanRecord:
        scan = self._advance(scan_id, "open cases")
        analysis = self.repository.get_document(scan_id, "analysis")
        # Rings arrive largest first and the queue shows the newest case first, so open them in reverse.
        case_ids = [self._open_case(scan, ring, analysis["modelVersion"]) for ring in reversed(analysis["rings"])][::-1]
        nodes = [
            {**account, "caseId": case_ids[account["ring"]] if account["ring"] is not None else None} for account in analysis["accounts"]
        ]
        events = self.repository.get_document(scan_id, "input")["events"]
        self.repository.save_links(events, int(time.time()) + HISTORY_DAYS * 86_400)
        finished = scan.model_copy(
            update={
                "status": "succeeded",
                "stage": "done",
                "updatedAt": utc_now(),
                "nodes": [{key: value for key, value in node.items() if key != "ring"} for node in nodes],
                "edges": analysis["links"],
                "linksOmitted": analysis["linksOmitted"],
                "caseIds": case_ids,
            }
        )
        self.repository.update_scan(finished)
        self.repository.put_audit(
            AuditRecord(
                auditId=str(uuid4()),
                occurredAt=finished.updatedAt,
                eventType="SCAN_SUCCEEDED",
                actorId="system",
                scanId=scan_id,
                attributes={"accounts": len(nodes), "cases": len(case_ids), "modelVersion": analysis["modelVersion"]},
            )
        )
        metric("CasesOpened", len(case_ids))
        metric("ScansSucceeded", 1)
        # Guests may upload anything, so their data says nothing about drift in real traffic.
        if analysis["scoreDrift"] is not None and not self.repository.workspace:
            metric("ScoreDriftPsi", analysis["scoreDrift"], "None")
        return finished

    def fail(self, scan_id: str) -> ScanRecord:
        scan = self._require(scan_id)
        if scan.status in TERMINAL:
            return scan
        failed = scan.model_copy(update={"status": "failed", "safeError": "The scan could not be completed.", "updatedAt": utc_now()})
        self.repository.update_scan(failed)
        metric("ScansFailed", 1)
        return failed

    def run(self, scan_id: str, analyze: Analyzer) -> ScanRecord:
        """Every step in one process. Used by tests and the local server; AWS runs the same steps from Step Functions."""
        try:
            self.prepare(scan_id)
            self.score(scan_id, analyze)
            return self.finalize(scan_id)
        except Exception as error:
            log_failure("scan_failed", scan_id, error)
            return self.fail(scan_id)

    def _require(self, scan_id: str) -> ScanRecord:
        scan = self.repository.get_scan(scan_id)
        if scan is None:
            raise KeyError(scan_id)
        return scan

    def _advance(self, scan_id: str, stage: str) -> ScanRecord:
        scan = self._require(scan_id)
        if scan.status in TERMINAL:
            raise ConflictError("The scan is already finished")
        updated = scan.model_copy(update={"status": "running", "stage": stage, "updatedAt": utc_now()})
        self.repository.update_scan(updated)
        return updated

    def _open_case(self, scan: ScanRecord, ring: dict[str, Any], model_version: str) -> str:
        # Derived, not random: a retried or duplicated delivery finds the case it already opened.
        case_id = str(uuid5(NAMESPACE_URL, f"trustgraph:{scan.scanId}:{'|'.join(sorted(ring['tokens']))}"))
        created = utc_now()
        evidence = [Evidence(evidenceId=f"evd-{case_id[:8]}-{number}", **item) for number, item in enumerate(ring["evidence"], start=1)]
        recommendation = Recommendation(
            recommendationId=str(uuid5(NAMESPACE_URL, f"{case_id}:{model_version}")),
            caseId=case_id,
            createdAt=created,
            modelVersion=model_version,
            score=ring["score"],
            recommendation="review",
            evidenceIds=[item.evidenceId for item in evidence],
        )
        case = CaseRecord(
            caseId=case_id,
            scanId=scan.scanId,
            accountTokens=ring["tokens"],
            accountAlias=ring["members"][0],
            members=ring["members"],
            status="open",
            detection=ring["detection"],
            pattern=ring["pattern"],
            score=ring["score"],
            createdAt=created,
            embedding=ring["embedding"],
            evidence=evidence,
            recommendation=recommendation,
        )
        audit = AuditRecord(
            auditId=str(uuid4()),
            occurredAt=created,
            eventType="MODEL_RECOMMENDATION_CREATED",
            actorId="system",
            caseId=case_id,
            scanId=scan.scanId,
            attributes={"recommendationId": recommendation.recommendationId, "modelVersion": model_version, "accounts": len(case.members)},
        )
        self.repository.create_case(case, audit)
        return case_id
