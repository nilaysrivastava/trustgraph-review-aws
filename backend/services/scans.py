from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from backend.domain.models import AuditRecord, CaseRecord, Evidence, Recommendation, ScanRecord, ScanRequest
from backend.domain.security import sanitize_event
from backend.repositories.base import Repository
from model_pipeline.online import OnlineInference

BUNDLE_PATH = Path(__file__).parents[2] / "model_pipeline" / "artifacts" / "v1"


def _now() -> str:
    return datetime.now(UTC).isoformat()


class ScanService:
    def __init__(self, repository: Repository, token_secret: bytes, bundle_path: Path = BUNDLE_PATH) -> None:
        self.repository = repository
        self.token_secret = token_secret
        self.inference = OnlineInference(bundle_path)

    def create(self, request: ScanRequest, scan_id: str | None = None) -> tuple[ScanRecord, list[dict[str, Any]]]:
        scan_id = scan_id or str(uuid4())
        timestamp = _now()
        scan = ScanRecord(
            scanId=scan_id, status="queued", createdAt=timestamp, updatedAt=timestamp, source=request.source, stage="validate"
        )
        self.repository.put_scan(scan)
        sanitized = [sanitize_event(event.model_dump(mode="json", exclude_none=True), self.token_secret) for event in request.events]
        object_key = self.repository.put_sanitized_input(scan_id, {"source": request.source, "events": sanitized})
        scan = scan.model_copy(update={"objectKey": object_key, "stage": "persist input", "updatedAt": _now()})
        self.repository.put_scan(scan)
        return scan, sanitized

    def process(
        self, scan_id: str, sanitized: list[dict[str, Any]], fail_at: str | None = None, predictions: list[dict[str, Any]] | None = None
    ) -> ScanRecord:
        scan = self.repository.get_scan(scan_id)
        if scan is None:
            raise KeyError(scan_id)
        try:
            scan = scan.model_copy(update={"status": "running", "stage": "sanitize/tokenize", "updatedAt": _now()})
            self.repository.put_scan(scan)
            if fail_at == "sanitize/tokenize":
                raise RuntimeError("injected failure")
            scan = scan.model_copy(update={"stage": "project graph"})
            self.repository.put_scan(scan)
            projection, nodes, tensor = self.inference.feature_tensor(sanitized)
            if fail_at == "project graph":
                raise RuntimeError("injected failure")
            predictions = predictions if predictions is not None else self.inference.predict(sanitized)
            predictions_by_node = {item["accountToken"]: item for item in predictions}
            degrees = {node: int(tensor[index][0]) for index, node in enumerate(nodes)}
            node_output: list[dict[str, Any]] = []
            all_evidence_ids: list[str] = []
            for index, node in enumerate(nodes):
                prediction = predictions_by_node[node]
                pattern = self._pattern(tensor[index])
                needs_review = bool(prediction["review"]) or pattern != "normal"
                evidence_id = f"evd-{scan_id[:8]}-{index}"
                evidence = Evidence(
                    evidenceId=evidence_id,
                    claim=f"Opaque account has {degrees[node]} projected neighbors with pattern {pattern}.",
                    sourceType="deterministic_feature",
                    sourceRef=f"scan:{scan_id}:node:{index}",
                    attributes={"degree": degrees[node], "pattern": pattern, "score": round(float(prediction["score"]), 6)},
                )
                all_evidence_ids.append(evidence_id)
                alias = f"account-{index + 1:03d}"
                node_status = "high_risk" if needs_review and float(prediction["score"]) >= 0.75 else "review" if needs_review else "normal"
                node_output.append(
                    {
                        "id": alias,
                        "score": prediction["score"],
                        "pattern": pattern,
                        "evidenceIds": [evidence_id],
                        "status": node_status,
                    }
                )
                if needs_review:
                    self._create_case(scan_id, node, alias, pattern, float(prediction["score"]), tensor[index], evidence)
            aliases = {node: f"account-{index + 1:03d}" for index, node in enumerate(nodes)}
            edges = [
                {
                    "source": aliases[edge.source],
                    "target": aliases[edge.target],
                    "weight": edge.weight,
                    "sharedTypes": list(edge.shared_types),
                }
                for edge in projection.edges
            ]
            scan = scan.model_copy(
                update={
                    "status": "succeeded",
                    "stage": "finalize scan",
                    "updatedAt": _now(),
                    "nodes": node_output,
                    "edges": edges,
                    "evidenceIds": all_evidence_ids,
                }
            )
            self.repository.put_scan(scan)
            self.repository.put_audit(
                AuditRecord(
                    auditId=str(uuid4()),
                    occurredAt=_now(),
                    eventType="SCAN_SUCCEEDED",
                    actorId="system",
                    scanId=scan_id,
                    attributes={"nodeCount": len(nodes), "edgeCount": len(edges)},
                )
            )
            return scan
        except Exception:
            failed = scan.model_copy(update={"status": "failed", "safeError": "The scan could not be completed.", "updatedAt": _now()})
            self.repository.put_scan(failed)
            return failed

    @staticmethod
    def _pattern(row: list[float]) -> str:
        if row[2] >= 4 and row[3] >= 4:
            return "dense_collusion"
        if row[2] >= 4:
            return "shared_device"
        if row[0] >= 4:
            return "fan_out"
        if row[3] >= 2:
            return "cycle"
        return "normal"

    def _create_case(
        self, scan_id: str, token: str, alias: str, pattern: str, score: float, embedding: list[float], evidence: Evidence
    ) -> None:
        case_id = str(uuid4())
        created = _now()
        recommendation = Recommendation(
            recommendationId=str(uuid4()),
            caseId=case_id,
            createdAt=created,
            modelVersion=self.inference.bundle.state["modelVersion"],
            score=score,
            recommendation="review",
            evidenceIds=[evidence.evidenceId],
        )
        case = CaseRecord(
            caseId=case_id,
            scanId=scan_id,
            accountToken=token,
            accountAlias=alias,
            status="open",
            pattern=pattern,
            score=score,
            createdAt=created,
            embedding=embedding,
            evidence=[evidence],
            recommendation=recommendation,
        )
        self.repository.put_case(case)
        self.repository.put_audit(
            AuditRecord(
                auditId=str(uuid4()),
                occurredAt=created,
                eventType="MODEL_RECOMMENDATION_CREATED",
                actorId="system",
                caseId=case_id,
                scanId=scan_id,
                attributes={"recommendationId": recommendation.recommendationId, "modelVersion": recommendation.modelVersion},
            )
        )
