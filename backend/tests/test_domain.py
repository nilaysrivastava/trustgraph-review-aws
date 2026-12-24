from __future__ import annotations

import json
from typing import Any

import pytest
from botocore.exceptions import ClientError

from backend.domain.models import CaseRecord, Evidence
from backend.domain.security import redact_text, sanitize_event, tokenize
from backend.services.chat import EVIDENCE_UNAVAILABLE, answer
from backend.services.precedents import cosine
from backend.tests.test_repository_contract import make_case


@pytest.mark.parametrize(
    ("field", "left", "right", "same"),
    [
        ("contact", "+91 98765 43210", "098765-43210", True),
        ("contact", "9876543210", "+91-9876543210", True),
        ("contact", "9876543210", "9876543211", False),
        ("contact", "phone-g1-a12", "phone-g11-a2", False),
        ("ip", "2001:db8:1:2:aaaa::1", "2001:0db8:0001:0002:bbbb::2", True),
        ("ip", "2001:db8:1:2::1", "2001:db8:1:3::1", False),
        ("ip", "::ffff:203.0.113.7", "203.0.113.7", True),
        ("ip", "203.0.113.7", "203.0.113.8", False),
        ("email", " Asha@Mail.example ", "asha@mail.example", True),
    ],
)
def test_equivalent_identifiers_share_a_token(field: str, left: str, right: str, same: bool) -> None:
    assert (tokenize(field, left, b"key") == tokenize(field, right, b"key")) is same


def test_tokens_are_keyed_versioned_and_field_separated() -> None:
    assert tokenize("email", "a@b.example", b"key") != tokenize("vpa", "a@b.example", b"key")
    assert tokenize("email", "a@b.example", b"key") != tokenize("email", "a@b.example", b"other")
    assert tokenize("email", "a@b.example", b"key").startswith("k1_")


def test_blank_identifiers_do_not_link_accounts() -> None:
    assert sanitize_event({"accountAlias": "a", "email": "  ", "eventId": "1"}, b"k").keys() == {"accountToken", "eventId"}


@pytest.mark.parametrize("secret", ["asha@upi", "+91 98765 43210", "4111 1111 1111 1111", "8.8.8.8", "2001:db8::1"])
def test_free_text_redaction(secret: str) -> None:
    assert secret not in redact_text(f"Is {secret} linked to 3 of 5 accounts?")
    assert "3 of 5 accounts" in redact_text(f"Is {secret} linked to 3 of 5 accounts?")


class FakeBedrock:
    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.request: dict[str, Any] = {}

    def converse(self, **kwargs: Any) -> dict[str, Any]:
        self.request = kwargs
        if isinstance(self.reply, Exception):
            raise self.reply
        text = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
        return {"output": {"message": {"content": [{"text": text}]}}}


@pytest.fixture
def case() -> CaseRecord:
    claims = [
        "4 of 5 accounts share the same card; the widest is used by 4 accounts.",
        "Hiding card links lowers the average model score from 93% to 12%.",
    ]
    evidence = [
        Evidence(evidenceId=f"evd-{n}", claim=claim, sourceType="t", attributes={"relation": "card"}) for n, claim in enumerate(claims, 1)
    ]
    return make_case(evidence=evidence)


def test_chat_sends_the_question_without_identifiers(case: CaseRecord) -> None:
    """The first version never sent the question at all, so the model could not answer it."""
    client = FakeBedrock({"supported": True, "answer": "4 of 5 accounts share a card.", "evidenceIds": ["evd-1", "invented"]})
    result = answer(client, "model", case, "Does asha@upi share a card?")
    prompt = client.request["messages"][0]["content"][0]["text"]
    assert "share a card?" in prompt and "asha@upi" not in prompt and case.accountTokens[0] not in prompt
    assert result == {"answer": "4 of 5 accounts share a card.", "evidenceIds": ["evd-1"], "source": "bedrock"}


@pytest.mark.parametrize(
    "reply",
    [
        {"supported": True, "answer": "17 accounts share a card.", "evidenceIds": ["evd-1"]},
        {"supported": True, "answer": "They share a card.", "evidenceIds": ["invented"]},
        {"supported": True, "answer": "They share a card.", "evidenceIds": []},
        {"supported": False, "answer": "No idea.", "evidenceIds": ["evd-1"]},
    ],
    ids=["invented-number", "invented-citation", "no-citation", "unsupported"],
)
def test_ungrounded_answers_are_refused(case: CaseRecord, reply: dict[str, Any]) -> None:
    assert answer(FakeBedrock(reply), "model", case, "How many share a card?")["answer"] == EVIDENCE_UNAVAILABLE


@pytest.mark.parametrize(
    "reply",
    ["not json", TimeoutError(), ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse")],
    ids=["text", "timeout", "throttled"],
)
def test_chat_falls_back_to_quoting_evidence(case: CaseRecord, reply: Any) -> None:
    result = answer(FakeBedrock(reply), "model", case, "How many accounts share a card?")
    assert result["source"] == "deterministic_fallback" and result["evidenceIds"] == ["evd-1", "evd-2"]


def test_chat_without_a_model_refuses_what_evidence_cannot_answer(case: CaseRecord) -> None:
    assert answer(None, "", case, "Where does this customer live?")["source"] == "evidence_gate"


def test_cosine_handles_zero_vectors() -> None:
    assert cosine([0.0, 0.0], [1.0, 2.0]) == 0.0
    assert cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
