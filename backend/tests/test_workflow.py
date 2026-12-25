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
    monkeypatch.setenv("GUEST_SCANS_PER_DAY", "5")
    workflow_module._repository.cache_clear()

    def send(method: str, path: str, body: Any = None, **options: Any) -> tuple[int, dict[str, Any]]:
        response = api_module.handler(api_event(method, path, body, stage="dev", **options), None)
        return response["statusCode"], json.loads(response["body"])

    return send


def inference() -> Any:
    module = importlib.import_module("inference.app")
    module._repository.cache_clear()
    return module


def run_state_machine(scan_id: str, workspace: str = "") -> None:
    """Walk the task states of the deployed definition in order, using the real Lambda handlers."""
    states = load_template()["Resources"]["ScanStateMachine"]["Properties"]["Definition"]["States"]
    handlers = {"WorkflowFunction.Arn": workflow_module.handler, "InferenceFunction.Arn": inference().handler}
    name, current = "Prepare", {"scanId": scan_id, "workspace": workspace}
    while True:
        state = states[name]
        payload = {
            key.removesuffix(".$"): current[value.removeprefix("$.")] if key.endswith(".$") else value
            for key, value in state["Parameters"]["Payload"].items()
        }
        assert handlers[state["Parameters"]["FunctionName"]](payload, None) == current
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
    workflow_module.handler({"scanId": queued["scanId"], "workspace": "", "step": "fail"}, None)  # what the Catch does next
    assert deployed("GET", f"/v1/scans/{queued['scanId']}")[1]["status"] == "succeeded"
    assert deployed("GET", "/v1/metrics")[1]["cases"]["total"] == 1


def test_finalize_can_be_retried_after_a_crash_halfway(deployed: Deployed, monkeypatch: pytest.MonkeyPatch) -> None:
    _, queued = deployed("POST", "/v1/scans", mule_ring())
    scan_id = queued["scanId"]
    pipeline = ScanPipeline(AwsRepository("test-table", "test-bucket"))
    pipeline.prepare(scan_id)
    inference().handler({"scanId": scan_id, "workspace": ""}, None)
    with monkeypatch.context() as patch:
        patch.setattr(pipeline.repository, "save_links", lambda *_: (_ for _ in ()).throw(RuntimeError("crash after cases were written")))
        with pytest.raises(RuntimeError):
            pipeline.finalize(scan_id)
    assert pipeline.finalize(scan_id).status == "succeeded"
    assert deployed("GET", "/v1/metrics")[1]["cases"]["total"] == 1


def test_failure_is_recorded_once_without_details(deployed: Deployed) -> None:
    _, queued = deployed("POST", "/v1/scans", mule_ring())
    for _ in range(2):
        workflow_module.handler({"scanId": queued["scanId"], "workspace": "", "step": "fail"}, None)
    _, scan = deployed("GET", f"/v1/scans/{queued['scanId']}")
    assert (scan["status"], scan["safeError"]) == ("failed", "The scan could not be completed.")
    assert deployed("GET", "/v1/metrics")[1]["scans"]["byStatus"] == {"failed": 1}


def test_unknown_step_is_an_error(deployed: Deployed) -> None:
    with pytest.raises(ValueError, match="Unknown step"):
        workflow_module.handler({"scanId": "x", "workspace": "", "step": "nope"}, None)


def test_everything_a_guest_writes_stays_in_their_workspace_and_expires(deployed: Deployed) -> None:
    """Checks the stored items themselves, so a key written without its workspace fails here whatever the API returns."""
    _, session = deployed("POST", "/v1/guest/session", user=None)
    guest = {"headers": {"authorization": f"Bearer {session['reviewers'][0]['token']}"}, "user": None}
    workspace = session["reviewers"][0]["token"].split(".")[1]
    _, queued = deployed("POST", "/v1/guest/scans", mule_ring(), **guest)
    run_state_machine(queued["scanId"], workspace)
    _, scan = deployed("GET", f"/v1/guest/scans/{queued['scanId']}", **guest)
    body = {"decision": "flag", "reason": "Reviewed the evidence.", "expectedVersion": 0}
    assert deployed("POST", f"/v1/guest/cases/{scan['caseIds'][0]}/decision", body, **guest)[0] == 201

    items = boto3.client("dynamodb").scan(TableName="test-table")["Items"]
    owned = [item for item in items if not item["PK"]["S"].startswith("ALLOWANCE#")]
    kinds = {item["PK"]["S"].split("#")[2] for item in owned}
    assert kinds == {"SCAN", "CASE", "AUDIT", "CLAIM", "LINK", "COUNTERS"}
    for item in owned:
        partitions = [item[name]["S"] for name in ("PK", "GSI1PK", "GSI2PK") if name in item]
        assert all(partition.startswith(f"GUEST#{workspace}#") for partition in partitions), partitions
    assert all("expiresAt" in item for item in items)
    objects = boto3.client("s3").list_objects_v2(Bucket="test-bucket")["Contents"]
    assert objects and all(item["Key"].startswith(f"guests/{workspace}/") for item in objects)
