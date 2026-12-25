from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
import yaml
from moto import mock_aws

from backend.functions.api.app import Application
from backend.repositories.aws import AwsRepository
from backend.repositories.base import Repository
from backend.repositories.memory import InMemoryRepository
from backend.services.scans import ScanPipeline
from model_pipeline.analysis import analyze
from model_pipeline.serving import RiskModel

ROOT = Path(__file__).parents[2]
REGION = "ap-south-1"
TOKEN_SECRET, WEBHOOK_SECRET = b"test-token-key", b"test-webhook-key"
MODEL = RiskModel()


class SamLoader(yaml.SafeLoader):
    pass


def _tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


SamLoader.add_multi_constructor("!", _tag)


def load_template() -> dict[str, Any]:
    template: dict[str, Any] = yaml.load((ROOT / "infra" / "template.yaml").read_text(), Loader=SamLoader)
    return template


def create_aws_resources() -> None:
    """Create the table from the deployed template, so code and infrastructure cannot disagree about keys or indexes."""
    table = load_template()["Resources"]["ApplicationTable"]["Properties"]
    wanted = ("BillingMode", "AttributeDefinitions", "KeySchema", "GlobalSecondaryIndexes")
    boto3.client("dynamodb").create_table(TableName="test-table", **{key: table[key] for key in wanted})
    boto3.client("s3").create_bucket(Bucket="test-bucket", CreateBucketConfiguration={"LocationConstraint": REGION})


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in [key for key in os.environ if key.startswith("AWS_")]:
        monkeypatch.delenv(name)
    fake = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_DEFAULT_REGION": REGION}
    for name, value in {**fake, "TABLE_NAME": "test-table", "ARTIFACT_BUCKET": "test-bucket"}.items():
        monkeypatch.setenv(name, value)
    with mock_aws():
        create_aws_resources()
        yield


@pytest.fixture(params=["memory", "aws"])
def repository(request: pytest.FixtureRequest) -> Repository:
    """Every test using this fixture runs against both adapters."""
    if request.param == "memory":
        return InMemoryRepository()
    request.getfixturevalue("aws")
    return AwsRepository("test-table", "test-bucket")


def run_analysis(events: list[dict[str, Any]], history: list[dict[str, Any]]) -> dict[str, Any]:
    return analyze(MODEL, events, history)


@pytest.fixture
def application(repository: Repository) -> Application:
    return Application(
        repository,
        token_secret=TOKEN_SECRET,
        webhook_secret=WEBHOOK_SECRET,
        start_scan=lambda workspace, scan_id: ScanPipeline(repository.for_workspace(workspace)).run(scan_id, run_analysis),
    )


@pytest.fixture
def sample_payload() -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((ROOT / "sample-data" / "synthetic-payments.json").read_text())
    return payload


Call = Callable[..., tuple[int, dict[str, Any]]]


def api_event(
    method: str,
    path: str,
    body: Any = None,
    query: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    user: str | None = "analyst-1",
    groups: str = "[analyst]",
    stage: str = "$default",
) -> dict[str, Any]:
    claims = {"sub": user, "cognito:groups": groups} if user else {}
    return {
        "rawPath": path if stage == "$default" else f"/{stage}{path}",
        "requestContext": {"stage": stage, "http": {"method": method}, "authorizer": {"jwt": {"claims": claims}}},
        "headers": {"x-idempotency-key": "test-scan-request-0001", **(headers or {})},
        "queryStringParameters": query,
        "body": body if isinstance(body, str) or body is None else json.dumps(body),
    }


@pytest.fixture
def call(application: Application) -> Call:
    def send(method: str, path: str, body: Any = None, **options: Any) -> tuple[int, dict[str, Any]]:
        response = application.handle(api_event(method, path, body, **options))
        return int(response["statusCode"]), json.loads(response["body"])

    return send
