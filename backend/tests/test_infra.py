from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest
import yaml

from backend.functions.api.app import Application
from backend.repositories.memory import InMemoryRepository
from backend.tests.conftest import ROOT, SamLoader, load_template

RESOURCES: dict[str, Any] = load_template()["Resources"]


def properties(name: str) -> dict[str, Any]:
    result: dict[str, Any] = RESOURCES[name]["Properties"]
    return result


def handler_routes() -> set[tuple[str, str]]:
    application = Application(InMemoryRepository(), token_secret=b"", webhook_secret=b"", start_scan=lambda _: None)
    names = {"case_id": "caseId", "scan_id": "scanId"}
    routes = {
        (method, re.sub(r"\(\?P<(\w+)>[^)]*\)", lambda m: f"{{{names[m[1]]}}}", pattern.pattern))
        for method, pattern, *_ in application.routes
    }
    return routes | {("POST", "/v1/webhooks/payments"), ("GET", "/health")}


def test_handler_template_and_openapi_agree_on_every_route() -> None:
    template = {
        (event["Properties"]["Method"], event["Properties"]["Path"])
        for name in ("ApiFunction", "HealthFunction")
        for event in properties(name)["Events"].values()
    }
    document = yaml.safe_load((ROOT / "docs" / "openapi.yaml").read_text())
    openapi = {(method.upper(), path) for path, item in document["paths"].items() for method in item if method in {"get", "post"}}
    assert handler_routes() == template == openapi


def test_only_health_and_the_signed_webhook_are_public() -> None:
    assert properties("HttpApi")["Auth"]["DefaultAuthorizer"] == "CognitoAuthorizer"
    events = {**properties("ApiFunction")["Events"], **properties("HealthFunction")["Events"]}
    assert {name for name, event in events.items() if "Auth" in event["Properties"]} == {"Webhook", "Health"}
    assert properties("HttpApi")["CorsConfiguration"]["AllowOrigins"] == ["AllowedOrigin"]
    assert properties("HttpApi")["DefaultRouteSettings"]["ThrottlingRateLimit"] > 0


def test_strangers_cannot_sign_themselves_up() -> None:
    assert properties("UserPool")["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] is True
    assert {properties("AnalystGroup")["GroupName"], properties("AuditorGroup")["GroupName"]} == {"analyst", "auditor"}


def test_data_policy_is_least_privilege_and_audit_is_append_only() -> None:
    statements = properties("DataAccessPolicy")["PolicyDocument"]["Statement"]
    allowed = {action for item in statements if item["Effect"] == "Allow" for action in item["Action"]}
    assert not allowed & {"dynamodb:Scan", "dynamodb:DeleteItem", "dynamodb:*", "s3:*", "s3:DeleteObject"}
    deny = next(item for item in statements if item["Effect"] == "Deny")
    assert {"dynamodb:UpdateItem", "dynamodb:DeleteItem"} <= set(deny["Action"])
    assert deny["Condition"]["ForAnyValue:StringLike"]["dynamodb:LeadingKeys"] == ["AUDIT#*"]
    text = (ROOT / "infra" / "template.yaml").read_text()
    assert 'Resource: "*"' not in text and "CrudPolicy" not in text


def test_workflow_passes_only_ids_retries_and_records_failure() -> None:
    states = properties("ScanStateMachine")["Definition"]["States"]
    tasks = {name: state for name, state in states.items() if state["Type"] == "Task"}
    assert set(tasks) == {"Prepare", "Score", "Finalize", "RecordFailure"}
    for name, state in tasks.items():
        assert set(state["Parameters"]["Payload"]) <= {"scanId.$", "step"}
        assert state["Retry"][0] == {"ErrorEquals": ["ConflictError"], "MaxAttempts": 0}
        assert name == "RecordFailure" or state["Catch"][0]["Next"] == "RecordFailure"
    target = properties("ScanRequestedRule")["Targets"][0]
    assert target["DeadLetterConfig"] and target["RetryPolicy"]


def test_data_stores_are_encrypted_private_recoverable_and_retained() -> None:
    table, bucket = properties("ApplicationTable"), properties("ArtifactBucket")
    assert table["PointInTimeRecoverySpecification"]["PointInTimeRecoveryEnabled"] is True
    assert table["SSESpecification"]["SSEEnabled"] is True and table["TimeToLiveSpecification"]["AttributeName"] == "expiresAt"
    assert all(bucket["PublicAccessBlockConfiguration"].values())
    assert {RESOURCES[name]["DeletionPolicy"] for name in ("ApplicationTable", "ArtifactBucket")} == {"Retain"}
    # Payment documents expire. The aliased graph shown next to a case does not.
    expiring = {rule["Prefix"] for rule in bucket["LifecycleConfiguration"]["Rules"]}
    assert expiring == {"scans/input/", "scans/window/", "scans/analysis/"}


def test_every_function_has_bounded_log_retention() -> None:
    groups = [value["Properties"] for value in RESOURCES.values() if value["Type"] == "AWS::Logs::LogGroup"]
    assert len(groups) == 5 and all(group["RetentionInDays"] <= 30 for group in groups)


def test_bootstrap_and_full_stack_define_shared_resources_identically() -> None:
    bootstrap = yaml.load((ROOT / "infra" / "ecr-bootstrap.yaml").read_text(), Loader=SamLoader)["Resources"]
    assert set(bootstrap) == {"InferenceRepository", "DeploymentArtifactsBucket", "DeploymentArtifactsBucketPolicy"}
    assert all(bootstrap[name] == RESOURCES[name] for name in bootstrap)


def test_repository_contains_no_aws_account_number() -> None:
    for path in [*(ROOT / "infra").rglob("*.*"), ROOT / "samconfig.toml.example"]:
        assert not re.search(r"\b\d{12}\b", path.read_text()), path


@pytest.mark.skipif(not shutil.which("make"), reason="make is not installed")
def test_lambda_package_contains_its_dependencies(tmp_path: Any) -> None:
    """SAM's default build found no requirements.txt and shipped the repository without pydantic."""
    command = ["make", "--dry-run", "build-ApiFunction", f"ARTIFACTS_DIR={tmp_path}"]
    recipe = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert "backend/requirements.lock" in recipe and "manylinux2014_aarch64" in recipe
    locked = (ROOT / "backend" / "requirements.lock").read_text()
    assert "pydantic==" in locked and "boto3==" in locked and "numpy==" not in locked
    for name in ("HealthFunction", "ApiFunction", "WorkflowFunction"):
        assert RESOURCES[name]["Metadata"]["BuildMethod"] == "makefile"


def test_sample_data_matches_the_copy_served_to_browsers() -> None:
    copies = [ROOT / "sample-data" / "synthetic-payments.json", ROOT / "frontend" / "public" / "synthetic-payments.json"]
    assert json.loads(copies[0].read_text()) == json.loads(copies[1].read_text())


def test_model_card_matches_the_shipped_model() -> None:
    from model_pipeline.bundle import load_bundle
    from scripts.model_card import render

    assert (ROOT / "MODEL_CARD.md").read_text() == render(load_bundle().metadata), "run: python -m scripts.model_card"
