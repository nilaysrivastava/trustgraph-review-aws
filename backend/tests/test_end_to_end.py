from __future__ import annotations

import json
from typing import Any

import pytest

from backend.tests.conftest import api_event
from model_pipeline.model import LogisticModel


def response_body(response: dict[str, Any]) -> dict[str, Any]:
    return json.loads(response["body"])


def test_complete_local_backend_flow(application: Any, sample_payload: dict[str, Any]) -> None:
    created = application.handle(api_event("POST", "/v1/scans", sample_payload))
    scan = response_body(created)
    assert created["statusCode"] == 202 and scan["status"] == "succeeded"

    fetched = response_body(application.handle(api_event("GET", f"/v1/scans/{scan['scanId']}")))
    assert fetched["nodes"] and fetched["edges"] and fetched["evidenceIds"]

    case_page = response_body(application.handle(api_event("GET", "/v1/cases", query={"status": "open"})))
    case_id = case_page["items"][0]["caseId"]
    case = response_body(application.handle(api_event("GET", f"/v1/cases/{case_id}")))
    recommendation = case["recommendation"]

    chat = response_body(
        application.handle(api_event("POST", f"/v1/cases/{case_id}/chat", {"question": "What does the degree evidence show?"}))
    )
    assert chat["evidenceIds"]

    unsupported = response_body(
        application.handle(api_event("POST", f"/v1/cases/{case_id}/chat", {"question": "Where does this customer live?"}))
    )
    assert not unsupported["evidenceIds"]

    decision = response_body(
        application.handle(
            api_event(
                "POST",
                f"/v1/cases/{case_id}/decision",
                {"decision": "clear", "reason": "Reviewed all cited synthetic evidence.", "expectedVersion": 0},
            )
        )
    )
    assert decision["reviewerId"] == "reviewer-test"

    resolved = response_body(application.handle(api_event("GET", f"/v1/cases/{case_id}")))
    assert resolved["recommendation"] == recommendation
    assert resolved["decision"]["decision"] == "clear"
    audit = response_body(application.handle(api_event("GET", "/v1/audit", query={"caseId": case_id})))
    assert {item["eventType"] for item in audit["items"]} == {
        "MODEL_RECOMMENDATION_CREATED",
        "HUMAN_DECISION_RECORDED",
    }


def test_release_flow_is_idempotent_tokenized_and_load_only(
    application: Any, repository: Any, sample_payload: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("online inference attempted to train")

    monkeypatch.setattr(LogisticModel, "fit", forbidden)
    observed_widths: list[int] = []
    original_feature_tensor = application.scans.inference.feature_tensor

    def observe_feature_tensor(events: list[dict[str, Any]]) -> tuple[Any, list[str], list[list[float]]]:
        projection, nodes, tensor = original_feature_tensor(events)
        observed_widths.extend(len(row) for row in tensor)
        return projection, nodes, tensor

    monkeypatch.setattr(application.scans.inference, "feature_tensor", observe_feature_tensor)
    event = api_event("POST", "/v1/scans", sample_payload, headers={"x-idempotency-key": "release-proof-0001"})
    first = response_body(application.handle(event))
    second = response_body(application.handle(event))

    assert first["scanId"] == second["scanId"]
    assert len(repository.all_scans()) == 1
    assert first["status"] == "succeeded" and first["nodes"] and first["edges"]
    cases = repository.all_cases()
    assert cases and all(case.evidence for case in cases)
    expected_width = len(application.scans.inference.bundle.schema["features"])
    assert observed_widths and set(observed_widths) == {expected_width}
    stored = json.dumps(repository.inputs[first["scanId"]])
    for direct_identifier in ("acct-alpha", "device-shared-01", "card-shared-01", "203.0.113.10"):
        assert direct_identifier not in stored
    assert "accountToken" in stored and "deviceToken" in stored
