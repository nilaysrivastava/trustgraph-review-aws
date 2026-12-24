"""The deployed path: API Lambda -> EventBridge -> workflow and inference Lambdas, against emulated AWS services."""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable
from typing import Any

import boto3
import pytest

from backend.functions.api import app as api_module
from backend.functions.workflow import app as workflow_module
from backend.repositories.aws import AwsRepository
from backend.repositories.base import ConflictError
from backend.services.scans import ScanPipeline
from backend.tests.conftest import api_event, load_template
from backend.tests.test_api import mule_ring

Deployed = Callable[..., tuple[int, dict[str, Any]]]


@pytest.fixture
def deployed(aws: None, monkeypatch: pytest.MonkeyPatch) -> Deployed:
    secrets = boto3.client("secretsmanager")
    for variable, value in {"TOKENIZATION_SECRET_REFERENCE": "token-key", "WEBHOOK_SECRET_REFERENCE": "webhook-key"}.items():
        monkeypatch.setenv(variable, secrets.create_secret(Name=variable, SecretString=value)["ARN"])
    boto3.client("events").create_event_bus(Name="test-bus")
    monkeypatch.setenv("EVENT_BUS_NAME", "test-bus")
    monkeypatch.setattr(api_module, "_application", None)
    workflow_module._pipeline.cache_clear()

    def send(method: str, path: str, body: Any = None) -> tuple[int, dict[str, Any]]:
        response = api_module.handler(api_event(method, path, body, stage="dev"), None)
        return response["statusCode"], json.loads(response["body"])

    return send


def inference() -> Any:
    module = importlib.import_module("inference.app")
    module._pipeline.cache_clear()
    return module


def run_state_machine(scan_id: str) -> None:
    """Walk the task states of the deployed definition in order, using the real Lambda handlers."""
    states = load_template()["Resources"]["ScanStateMachine"]["Properties"]["Definition"]["States"]
    handlers = {"WorkflowFunction.Arn": workflow_module.handler, "InferenceFunction.Arn": inference().handler}
    name = "Prepare"
    while True:
        state = states[name]
        payload = {
            key.removesuffix(".$"): scan_id if key.endswith(".$") else value for key, value in state["Parameters"]["Payload"].items()
        }
        assert handlers[state["Parameters"]["FunctionName"]](payload, None) == {"scanId": scan_id}
        if state.get("End"):
            return
        name = state["Next"]


def test_deployed_path_end_to_end(deployed: Deployed) -> None:
    status, queued = deployed("POST", "/v1/scans", mule_ring())
    assert (status, queued["status"]) == (202, "queued")
    run_state_machine(queued["scanId"])
    _, scan = deployed("GET", f"/v1/scans/{queued['scanId']}")
    assert scan["status"] == "succeeded" and len(scan["caseIds"]) == 1 and scan["edges"]
    status, case = deployed("GET", f"/v1/cases/{scan['caseIds'][0]}")
    assert status == 200 and len(case["members"]) == 5


def test_duplicate_delivery_opens_no_second_case(deployed: Deployed) -> None:
    _, queued = deployed("POST", "/v1/scans", mule_ring())
    run_state_machine(queued["scanId"])
    with pytest.raises(ConflictError):
        run_state_machine(queued["scanId"])
    workflow_module.handler({"scanId": queued["scanId"], "step": "fail"}, None)  # what the Catch does next
    assert deployed("GET", f"/v1/scans/{queued['scanId']}")[1]["status"] == "succeeded"
    assert deployed("GET", "/v1/metrics")[1]["cases"]["total"] == 1


def test_finalize_can_be_retried_after_a_crash_halfway(deployed: Deployed, monkeypatch: pytest.MonkeyPatch) -> None:
    _, queued = deployed("POST", "/v1/scans", mule_ring())
    scan_id = queued["scanId"]
    pipeline = ScanPipeline(AwsRepository("test-table", "test-bucket"))
    pipeline.prepare(scan_id)
    inference().handler({"scanId": scan_id}, None)
    with monkeypatch.context() as patch:
        patch.setattr(pipeline.repository, "save_links", lambda *_: (_ for _ in ()).throw(RuntimeError("crash after cases were written")))
        with pytest.raises(RuntimeError):
            pipeline.finalize(scan_id)
    assert pipeline.finalize(scan_id).status == "succeeded"
    assert deployed("GET", "/v1/metrics")[1]["cases"]["total"] == 1


def test_failure_is_recorded_once_without_details(deployed: Deployed) -> None:
    _, queued = deployed("POST", "/v1/scans", mule_ring())
    for _ in range(2):
        workflow_module.handler({"scanId": queued["scanId"], "step": "fail"}, None)
    _, scan = deployed("GET", f"/v1/scans/{queued['scanId']}")
    assert (scan["status"], scan["safeError"]) == ("failed", "The scan could not be completed.")
    assert deployed("GET", "/v1/metrics")[1]["scans"]["byStatus"] == {"failed": 1}


def test_unknown_step_is_an_error() -> None:
    with pytest.raises(ValueError, match="Unknown step"):
        workflow_module.handler({"scanId": "x", "step": "nope"}, None)
