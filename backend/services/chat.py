from __future__ import annotations

import json
from typing import Any, Protocol

from botocore.exceptions import BotoCoreError, ClientError

from backend.domain.models import CaseRecord

EVIDENCE_UNAVAILABLE = "The stored evidence for this case does not support that claim."


class ConverseClient(Protocol):
    def converse(self, **kwargs: Any) -> dict[str, Any]: ...


def _relevant(case: CaseRecord, question: str) -> bool:
    searchable = " ".join(f"{item.evidenceId} {item.claim} {' '.join(item.attributes)}" for item in case.evidence).lower()
    terms = {term.strip(".,?!").lower() for term in question.split() if len(term.strip(".,?!")) >= 4}
    return bool(terms & set(searchable.split()))


def fallback(case: CaseRecord) -> dict[str, Any]:
    evidence_ids = [item.evidenceId for item in case.evidence[:5]]
    if not evidence_ids:
        return {"answer": EVIDENCE_UNAVAILABLE, "evidenceIds": [], "source": "deterministic_fallback"}
    return {
        "answer": (
            "The case contains structural signals that require human review; "
            "the cited evidence describes the available support, not a final decision."
        ),
        "evidenceIds": evidence_ids,
        "source": "deterministic_fallback",
    }


def answer(client: ConverseClient | None, model_id: str, case: CaseRecord, question: str) -> dict[str, Any]:
    if not _relevant(case, question):
        return {"answer": EVIDENCE_UNAVAILABLE, "evidenceIds": [], "source": "evidence_gate"}
    if client is None:
        return fallback(case)
    evidence = [item.model_dump() for item in case.evidence[:10]]
    prompt = json.dumps(
        {
            "instruction": (
                "Explain only the supplied tokenized evidence. Never make the final risk decision. Return JSON with answer and evidenceIds."
            ),
            "question": "Explain the supplied evidence relevant to the locally approved analyst question.",
            "evidence": evidence,
        },
        separators=(",", ":"),
    )
    try:
        response = client.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 400, "temperature": 0},
        )
        text = response["output"]["message"]["content"][0]["text"]
        parsed = json.loads(text)
        allowed = {item.evidenceId for item in case.evidence}
        cited = [value for value in parsed.get("evidenceIds", []) if value in allowed][:10]
        if not cited:
            return {"answer": EVIDENCE_UNAVAILABLE, "evidenceIds": [], "source": "evidence_gate"}
        return {"answer": str(parsed["answer"])[:2000], "evidenceIds": cited, "source": "bedrock"}
    except (BotoCoreError, ClientError, KeyError, TypeError, ValueError, TimeoutError, json.JSONDecodeError):
        return fallback(case)
