from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from datetime import date, datetime
from typing import Any
from uuid import uuid4

from botocore.config import Config
from pydantic import ValidationError

from backend.domain.auth import AuthenticationError, reviewer_identity
from backend.domain.models import CaseRecord, ChatRequest, DecisionRequest, ScanRecord, ScanRequest
from backend.repositories.aws import AwsRepository
from backend.repositories.base import ConflictError, Repository
from backend.repositories.memory import InMemoryRepository
from backend.services.cases import decide
from backend.services.chat import answer
from backend.services.metrics import operational_metrics
from backend.services.precedents import precedents
from backend.services.scans import ScanService
from backend.services.webhooks import WebhookError, verify_and_claim
from backend.shared.http import error_response, json_response
from backend.shared.logging import log

MAX_BODY_BYTES = 256 * 1024
MAX_PAGE_SIZE = 100


class Application:
    def __init__(
        self,
        repository: Repository,
        *,
        token_secret: bytes,
        webhook_secret: bytes,
        bedrock_client: Any = None,
        event_client: Any = None,
        event_bus_name: str = "",
        auto_process: bool = True,
    ) -> None:
        self.repository = repository
        self.scans = ScanService(repository, token_secret)
        self.webhook_secret = webhook_secret
        self.bedrock_client = bedrock_client
        self.event_client = event_client
        self.event_bus_name = event_bus_name
        self.auto_process = auto_process

    def handle(self, event: dict[str, Any]) -> dict[str, Any]:
        request_id = self._request_id(event)
        method = str(event.get("requestContext", {}).get("http", {}).get("method", event.get("httpMethod", "GET")))
        path = str(event.get("rawPath", event.get("path", "/")))
        log("request_received", request_id, method=method, path=path)
        try:
            reviewer = reviewer_identity(event) if path != "/v1/webhooks/razorpay" else "webhook:razorpay"
            if method == "POST" and path == "/v1/scans":
                scan_request = ScanRequest.model_validate_json(self._raw_body(event))
                headers = {key.lower(): value for key, value in event.get("headers", {}).items()}
                idempotency_key = headers.get("x-idempotency-key", "")
                if not 8 <= len(idempotency_key) <= 128:
                    raise ValueError("x-idempotency-key must contain 8 to 128 characters")
                request_key = hashlib.sha256(f"{reviewer}:{idempotency_key}".encode()).hexdigest()
                proposed_scan_id = str(uuid4())
                scan_id = self.repository.claim_scan_request(request_key, proposed_scan_id, int(time.time()) + 86_400)
                if scan_id != proposed_scan_id:
                    existing = self.repository.get_scan(scan_id)
                    if existing is None:
                        raise ConflictError("The idempotent scan is not available yet")
                    return json_response(202, self._scan_response(existing), request_id)
                scan, sanitized = self.scans.create(scan_request, scan_id)
                scan = self._dispatch(scan, sanitized)
                return json_response(202, self._scan_response(scan), request_id)
            if method == "GET" and path.startswith("/v1/scans/"):
                found_scan = self.repository.get_scan(path.rsplit("/", 1)[1])
                return (
                    json_response(200, self._scan_response(found_scan), request_id)
                    if found_scan
                    else error_response(404, "NOT_FOUND", "Scan not found.", request_id)
                )
            if method == "POST" and path == "/v1/webhooks/razorpay":
                raw = self._raw_body(event)
                headers = {key.lower(): value for key, value in event.get("headers", {}).items()}
                verify_and_claim(
                    self.repository,
                    body=raw,
                    signature=headers.get("x-razorpay-signature", ""),
                    timestamp=headers.get("x-webhook-timestamp", ""),
                    event_id=headers.get("x-event-id", ""),
                    secret=self.webhook_secret,
                )
                webhook_request = ScanRequest.model_validate_json(raw)
                scan, sanitized = self.scans.create(webhook_request)
                scan = self._dispatch(scan, sanitized)
                return json_response(202, {"scanId": scan.scanId, "status": scan.status}, request_id)
            if method == "GET" and path == "/v1/cases":
                query = event.get("queryStringParameters") or {}
                limit = self._limit(query.get("limit"))
                self._validate_filters(query)
                date_from = self._date_bound(query.get("dateFrom"), end=False)
                date_to = self._date_bound(query.get("dateTo"), end=True)
                cases, cursor = self.repository.list_cases(
                    limit,
                    query.get("cursor"),
                    query.get("status"),
                    query.get("pattern"),
                    query.get("scoreBand"),
                    date_from,
                    date_to,
                    query.get("search"),
                )
                return json_response(200, {"items": [self._case_response(item) for item in cases], "nextCursor": cursor}, request_id)
            if path.startswith("/v1/cases/"):
                suffix = path[len("/v1/cases/") :].split("/")
                case_id = suffix[0]
                case = self.repository.get_case(case_id)
                if not case:
                    return error_response(404, "NOT_FOUND", "Case not found.", request_id)
                if method == "GET" and len(suffix) == 1:
                    body = self._case_response(case)
                    body["precedents"] = precedents(self.repository, case)
                    return json_response(200, body, request_id)
                if method == "POST" and suffix[1:] == ["decision"]:
                    decision = decide(self.repository, case_id, DecisionRequest.model_validate_json(self._raw_body(event)), reviewer)
                    return json_response(201, decision.model_dump(mode="json"), request_id)
                if method == "POST" and suffix[1:] == ["chat"]:
                    chat_request = ChatRequest.model_validate_json(self._raw_body(event))
                    result = answer(self.bedrock_client, os.getenv("BEDROCK_MODEL_ID", "local-disabled"), case, chat_request.question)
                    return json_response(200, result, request_id)
            if method == "GET" and path == "/v1/audit":
                query = event.get("queryStringParameters") or {}
                date_from = self._date_bound(query.get("dateFrom"), end=False)
                date_to = self._date_bound(query.get("dateTo"), end=True)
                records, cursor = self.repository.list_audit(
                    self._limit(query.get("limit")),
                    query.get("cursor"),
                    query.get("caseId"),
                    query.get("actorId"),
                    query.get("eventType"),
                    date_from,
                    date_to,
                )
                return json_response(200, {"items": [item.model_dump(mode="json") for item in records], "nextCursor": cursor}, request_id)
            if method == "GET" and path == "/v1/metrics":
                return json_response(200, operational_metrics(self.repository), request_id)
            return error_response(404, "NOT_FOUND", "Route not found.", request_id)
        except AuthenticationError:
            return error_response(401, "UNAUTHORIZED", "Authentication is required.", request_id)
        except ValidationError as error:
            details = [{"field": ".".join(map(str, item["loc"])), "message": str(item["msg"])} for item in error.errors()[:20]]
            return error_response(400, "VALIDATION_ERROR", "The request is invalid.", request_id, details)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response(400, "MALFORMED_JSON", "The request body is not valid JSON.", request_id)
        except WebhookError as error:
            return error_response(401, "WEBHOOK_REJECTED", str(error), request_id)
        except ConflictError as error:
            return error_response(409, "CONFLICT", str(error), request_id)
        except ValueError as error:
            return error_response(400, "BAD_REQUEST", str(error), request_id)
        except Exception:
            log("request_failed", request_id, path=path)
            return error_response(500, "INTERNAL_ERROR", "The request could not be completed.", request_id)

    def _raw_body(self, event: dict[str, Any]) -> bytes:
        raw = event.get("body", "")
        encoded = raw.encode("utf-8") if isinstance(raw, str) else bytes(raw)
        if event.get("isBase64Encoded"):
            encoded = base64.b64decode(encoded, validate=True)
        if len(encoded) > MAX_BODY_BYTES:
            raise ValueError(f"Request body exceeds {MAX_BODY_BYTES} bytes")
        return encoded

    def _body(self, event: dict[str, Any]) -> Any:
        return json.loads(self._raw_body(event))

    @staticmethod
    def _limit(value: str | None) -> int:
        limit = 25 if value is None else int(value)
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}")
        return limit

    @staticmethod
    def _validate_filters(query: dict[str, str]) -> None:
        if query.get("status") not in {None, "open", "resolved"}:
            raise ValueError("status must be open or resolved")
        if query.get("scoreBand") not in {None, "low", "medium", "high"}:
            raise ValueError("scoreBand must be low, medium, or high")
        if len(query.get("search", "")) > 128:
            raise ValueError("search must not exceed 128 characters")

    @staticmethod
    def _date_bound(value: str | None, *, end: bool) -> str | None:
        if not value:
            return None
        try:
            if len(value) == 10:
                date.fromisoformat(value)
                return f"{value}T{'23:59:59.999999' if end else '00:00:00'}Z"
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return value
        except ValueError as error:
            raise ValueError("date filters must be ISO 8601 dates or datetimes") from error

    @staticmethod
    def _request_id(event: dict[str, Any]) -> str:
        headers = {key.lower(): value for key, value in event.get("headers", {}).items()}
        candidate = headers.get("x-request-id", "")
        return candidate if 1 <= len(candidate) <= 128 else str(uuid4())

    def _dispatch(self, scan: Any, sanitized: list[dict[str, Any]]) -> Any:
        if self.auto_process:
            return self.scans.process(scan.scanId, sanitized)
        if self.event_client is None:
            return self._dispatch_failure(scan)
        try:
            response = self.event_client.put_events(
                Entries=[
                    {
                        "EventBusName": self.event_bus_name,
                        "Source": "trustgraph.scans",
                        "DetailType": "ScanRequested",
                        "Detail": json.dumps({"scanId": scan.scanId, "objectKey": scan.objectKey}),
                    }
                ]
            )
            if int(response.get("FailedEntryCount", 0)):
                return self._dispatch_failure(scan)
        except Exception:
            return self._dispatch_failure(scan)
        return scan

    def _dispatch_failure(self, scan: ScanRecord) -> ScanRecord:
        failed = scan.model_copy(update={"status": "failed", "stage": "dispatch failed", "safeError": "The scan could not be started."})
        self.repository.put_scan(failed)
        return failed

    @staticmethod
    def _scan_response(scan: ScanRecord) -> dict[str, Any]:
        return scan.model_dump(mode="json", exclude={"objectKey"})

    @staticmethod
    def _case_response(case: CaseRecord) -> dict[str, Any]:
        return case.model_dump(mode="json", exclude={"accountToken", "embedding"})


def _secret(reference: str) -> bytes:
    import boto3

    response = boto3.client(
        "secretsmanager", config=Config(connect_timeout=2, read_timeout=2, retries={"max_attempts": 2})
    ).get_secret_value(SecretId=reference)
    return str(response["SecretString"]).encode()


def _build_application() -> Application:
    if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        import boto3

        repository: Repository = AwsRepository(os.environ["TABLE_NAME"], os.environ["ARTIFACT_BUCKET"])
        return Application(
            repository,
            token_secret=_secret(os.environ["TOKENIZATION_SECRET_REFERENCE"]),
            webhook_secret=_secret(os.environ["WEBHOOK_SECRET_REFERENCE"]),
            bedrock_client=boto3.client("bedrock-runtime", config=Config(connect_timeout=2, read_timeout=8, retries={"max_attempts": 2})),
            event_client=boto3.client("events", config=Config(connect_timeout=2, read_timeout=3, retries={"max_attempts": 2})),
            event_bus_name=os.environ["EVENT_BUS_NAME"],
            auto_process=False,
        )
    return Application(InMemoryRepository(), token_secret=b"local-test-tokenization-key", webhook_secret=b"local-test-webhook-key")


_application = _build_application()


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del context
    return _application.handle(event)
