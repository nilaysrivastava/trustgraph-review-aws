from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from datetime import date, datetime
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from backend.domain.auth import (
    ANALYST,
    AUDITOR,
    AuthenticationError,
    PermissionDenied,
    Principal,
    guest_key,
    guest_principal,
    open_guest_session,
    principal,
)
from backend.domain.models import AuditFilter, CaseFilter, CaseRecord, ChatRequest, DecisionRequest, ScanRecord, ScanRequest
from backend.repositories.base import Claim, ConflictError, Repository
from backend.services.cases import decide
from backend.services.chat import ConverseClient, answer
from backend.services.metrics import operational_metrics
from backend.services.precedents import precedents
from backend.services.scans import ScanPipeline
from backend.services.webhooks import WebhookError, verify
from backend.shared.http import error_response, json_response
from backend.shared.logging import log, log_failure, metric

MAX_BODY_BYTES = 512 * 1024
MAX_PAGE_SIZE = 100
UNCONFIRMED_CLAIM_SECONDS = 60
CLAIM_SECONDS = 86_400
GUEST_SCANS_PER_WORKSPACE = 10
GUEST_PATH = "/v1/guest"


class NotFound(LookupError):
    pass


class IdempotencyMismatch(ValueError):
    pass


class ScanNotStarted(RuntimeError):
    pass


class GuestLimit(RuntimeError):
    pass


class Request:
    def __init__(self, event: dict[str, Any]) -> None:
        context = event.get("requestContext", {})
        self.event = event
        self.method = str(context.get("http", {}).get("method", "GET"))
        # A named API Gateway stage appears in rawPath ("/dev/v1/scans"); "$default" does not.
        stage = context.get("stage", "$default")
        path = str(event.get("rawPath", "/"))
        self.path = path.removeprefix(f"/{stage}") if path.startswith(f"/{stage}/") else path
        self.headers = {key.lower(): value for key, value in (event.get("headers") or {}).items()}
        self.query: dict[str, str] = event.get("queryStringParameters") or {}
        candidate = self.headers.get("x-request-id", "")
        self.request_id = candidate if re.fullmatch(r"[\w.-]{1,128}", candidate) else str(uuid4())

    def body(self) -> bytes:
        raw = self.event.get("body") or ""
        try:
            encoded = base64.b64decode(raw, validate=True) if self.event.get("isBase64Encoded") else raw.encode()
        except binascii.Error as error:
            raise ValueError("Request body is not valid base64") from error
        if len(encoded) > MAX_BODY_BYTES:
            raise ValueError(f"Request body exceeds {MAX_BODY_BYTES} bytes")
        return bytes(encoded)

    def limit(self) -> int:
        value = self.query.get("limit", "25")
        if not value.isdecimal() or not 1 <= int(value) <= MAX_PAGE_SIZE:
            raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}")
        return int(value)

    def filters(self, *names: str) -> dict[str, Any]:
        values: dict[str, Any] = {name: self.query[name] for name in names if self.query.get(name)}
        for name in ("dateFrom", "dateTo"):
            if name in values:
                values[name] = _date_bound(values[name], end=name == "dateTo")
        return values


def _date_bound(value: str, *, end: bool) -> str:
    try:
        if len(value) == 10:
            date.fromisoformat(value)
            return f"{value}T{'23:59:59.999999' if end else '00:00:00.000000'}"
        return datetime.fromisoformat(value).isoformat(timespec="microseconds")
    except ValueError as error:
        raise ValueError("date filters must be ISO 8601 dates or datetimes") from error


class Application:
    def __init__(
        self,
        repository: Repository,
        *,
        token_secret: bytes,
        webhook_secret: bytes,
        start_scan: Callable[[str, str], object],
        guest_scans_per_day: int = 200,
        chat_client: ConverseClient | None = None,
        chat_model_id: str = "",
    ) -> None:
        self.repository = repository
        self.token_secret = token_secret
        self.guest_key = guest_key(token_secret)
        self.guest_scans_per_day = guest_scans_per_day
        self.webhook_secret = webhook_secret
        self.start_scan = start_scan
        self.chat_client = chat_client
        self.chat_model_id = chat_model_id
        write, read = (ANALYST,), (ANALYST, AUDITOR)
        case = r"/v1/cases/(?P<case_id>[\w-]{1,64})"
        self.routes: list[tuple[str, re.Pattern[str], tuple[str, ...], Callable[..., dict[str, Any]]]] = [
            ("POST", re.compile(r"/v1/scans"), write, self.create_scan),
            ("GET", re.compile(r"/v1/scans/(?P<scan_id>[\w-]{1,64})"), read, self.get_scan),
            ("GET", re.compile(r"/v1/cases"), read, self.list_cases),
            ("GET", re.compile(case), read, self.get_case),
            ("POST", re.compile(f"{case}/decision"), write, self.decide_case),
            ("POST", re.compile(f"{case}/chat"), write, self.chat),
            ("GET", re.compile(r"/v1/audit"), read, self.list_audit),
            ("GET", re.compile(r"/v1/metrics"), read, self.metrics),
        ]

    def handle(self, event: dict[str, Any]) -> dict[str, Any]:
        request = Request(event)
        started = time.perf_counter()
        response = self._respond(request)
        elapsed = round((time.perf_counter() - started) * 1000, 1)
        log("request", request.request_id, method=request.method, path=request.path, status=response["statusCode"], ms=elapsed)
        metric("ApiLatency", elapsed, "Milliseconds")
        return response

    def _respond(self, request: Request) -> dict[str, Any]:
        def fail(status: int, code: str, message: str, details: list[dict[str, str]] | None = None) -> dict[str, Any]:
            return error_response(status, code, message, request.request_id, details)

        try:
            if (request.method, request.path) == ("POST", "/v1/webhooks/payments"):
                return self.webhook(request)  # authenticated by its signature, not by a user token
            if (request.method, request.path) == ("POST", f"{GUEST_PATH}/session"):
                return json_response(201, open_guest_session(self.guest_key, int(time.time())), request.request_id)
            caller, path = self._identify(request)
            repository = self.repository.for_workspace(caller.workspace)
            for method, pattern, roles, route in self.routes:
                if method == request.method and (match := pattern.fullmatch(path)):
                    caller.require(*roles)
                    return route(request, caller, repository, **match.groupdict())
            raise NotFound("Route")
        except AuthenticationError:
            return fail(401, "UNAUTHORIZED", "Authentication is required.")
        except PermissionDenied as error:
            return fail(403, "FORBIDDEN", f"{error}.")
        except NotFound as error:
            return fail(404, "NOT_FOUND", f"{error} not found.")
        except WebhookError as error:
            return fail(401, "WEBHOOK_REJECTED", str(error))
        except ValidationError as error:
            details = [{"field": ".".join(map(str, item["loc"])), "message": str(item["msg"])} for item in error.errors()[:20]]
            return fail(400, "VALIDATION_ERROR", "The request is invalid.", details)
        except IdempotencyMismatch as error:
            return fail(422, "IDEMPOTENCY_KEY_REUSED", str(error))
        except ConflictError as error:
            return fail(409, "CONFLICT", str(error))
        except GuestLimit as error:
            return fail(429, "GUEST_LIMIT", str(error))
        except ScanNotStarted:
            return fail(503, "SCAN_NOT_STARTED", "The scan could not be started. Retry with the same idempotency key.")
        except ValueError as error:
            return fail(400, "BAD_REQUEST", str(error))
        except Exception as error:
            log_failure("request_failed", request.request_id, error, path=request.path)
            return fail(500, "INTERNAL_ERROR", "The request could not be completed.")

    def _identify(self, request: Request) -> tuple[Principal, str]:
        """Guests use the same routes as staff under /v1/guest. API Gateway lets those through, so their token is checked here."""
        if request.path.startswith(f"{GUEST_PATH}/"):
            guest = guest_principal(request.headers.get("authorization", ""), self.guest_key, int(time.time()))
            return guest, "/v1" + request.path.removeprefix(GUEST_PATH)
        return principal(request.event), request.path

    # Scans -------------------------------------------------------------------------------------------------------

    def create_scan(self, request: Request, caller: Principal, repository: Repository) -> dict[str, Any]:
        key = request.headers.get("x-idempotency-key", "")
        if not 8 <= len(key) <= 128:
            raise ValueError("x-idempotency-key must contain 8 to 128 characters")
        payload = ScanRequest.model_validate_json(request.body())
        scan, _ = self._submit(repository, payload, f"scan:{caller.subject}:{key}")
        return json_response(202, _scan_response(scan), request.request_id)

    def webhook(self, request: Request) -> dict[str, Any]:
        event_id, body = request.headers.get("x-event-id", ""), request.body()
        verify(
            body=body,
            signature=request.headers.get("x-webhook-signature", ""),
            timestamp=request.headers.get("x-webhook-timestamp", ""),
            event_id=event_id,
            secret=self.webhook_secret,
        )
        scan, created = self._submit(self.repository, ScanRequest.model_validate_json(body), f"webhook:{event_id}")
        # A duplicate is success, not an error: senders retry until they see a 2xx.
        return json_response(
            202 if created else 200, {"scanId": scan.scanId, "status": scan.status, "duplicate": not created}, request.request_id
        )

    def _submit(self, repository: Repository, payload: ScanRequest, idempotency_key: str) -> tuple[ScanRecord, bool]:
        """Start at most one scan per key. The claim lasts a minute until the scan is safely started, then a day."""
        key = hashlib.sha256(idempotency_key.encode()).hexdigest()
        fingerprint = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        now, scan_id = int(time.time()), str(uuid4())
        existing = repository.claim(key, Claim(scan_id, fingerprint), now, now + UNCONFIRMED_CLAIM_SECONDS)
        if existing:
            if existing.fingerprint != fingerprint:
                raise IdempotencyMismatch("This idempotency key was already used with a different request")
            found = repository.get_scan(existing.scan_id)
            if found is None:
                raise ConflictError("The first request with this key is still being processed")
            return found, False
        pipeline = ScanPipeline(repository)
        try:
            if repository.workspace:
                self._use_guest_allowance(repository.workspace, now)
            scan = pipeline.create(payload, scan_id, self.token_secret)
            try:
                self.start_scan(repository.workspace, scan_id)
            except Exception as error:
                log_failure("scan_dispatch_failed", scan_id, error)
                pipeline.fail(scan_id)
                raise ScanNotStarted from error
        except Exception:
            repository.release(key)
            raise
        repository.extend_claim(key, now + CLAIM_SECONDS)
        return repository.get_scan(scan_id) or scan, True

    def _use_guest_allowance(self, workspace: str, now: int) -> None:
        """Anyone may be a guest, so the scans of one guest and of all guests together are capped. The second cap bounds the bill."""
        expires = now + 2 * CLAIM_SECONDS
        if not self.repository.take(f"guest:{workspace}", GUEST_SCANS_PER_WORKSPACE, expires):
            raise GuestLimit(f"This guest workspace has used its {GUEST_SCANS_PER_WORKSPACE} scans.")
        if not self.repository.take(f"guests:{date.fromtimestamp(now)}", self.guest_scans_per_day, expires):
            raise GuestLimit("All guest scans for today are used. Please try again tomorrow.")

    def get_scan(self, request: Request, caller: Principal, repository: Repository, scan_id: str) -> dict[str, Any]:
        scan = repository.get_scan(scan_id)
        if scan is None:
            raise NotFound("Scan")
        return json_response(200, _scan_response(scan), request.request_id)

    # Cases -------------------------------------------------------------------------------------------------------

    @staticmethod
    def _case(repository: Repository, case_id: str) -> CaseRecord:
        case = repository.get_case(case_id)
        if case is None:
            raise NotFound("Case")
        return case

    def list_cases(self, request: Request, caller: Principal, repository: Repository) -> dict[str, Any]:
        filters = CaseFilter(**request.filters("status", "pattern", "scoreBand", "dateFrom", "dateTo", "search"))
        cases, cursor = repository.list_cases(filters, request.limit(), request.query.get("cursor"))
        return json_response(200, {"items": [_case_response(case) for case in cases], "nextCursor": cursor}, request.request_id)

    def get_case(self, request: Request, caller: Principal, repository: Repository, case_id: str) -> dict[str, Any]:
        case = self._case(repository, case_id)
        return json_response(200, {**_case_response(case), "precedents": precedents(repository, case)}, request.request_id)

    def decide_case(self, request: Request, caller: Principal, repository: Repository, case_id: str) -> dict[str, Any]:
        payload = DecisionRequest.model_validate_json(request.body())
        decision = decide(repository, self._case(repository, case_id), payload, caller.subject)
        return json_response(201, decision.model_dump(mode="json"), request.request_id)

    def chat(self, request: Request, caller: Principal, repository: Repository, case_id: str) -> dict[str, Any]:
        payload = ChatRequest.model_validate_json(request.body())
        client = None if caller.workspace else self.chat_client  # strangers never spend model tokens
        result = answer(client, self.chat_model_id, self._case(repository, case_id), payload.question)
        return json_response(200, result, request.request_id)

    # Oversight ---------------------------------------------------------------------------------------------------

    def list_audit(self, request: Request, caller: Principal, repository: Repository) -> dict[str, Any]:
        filters = AuditFilter(**request.filters("caseId", "actorId", "eventType", "dateFrom", "dateTo"))
        records, cursor = repository.list_audit(filters, request.limit(), request.query.get("cursor"))
        return json_response(200, {"items": [item.model_dump(mode="json") for item in records], "nextCursor": cursor}, request.request_id)

    def metrics(self, request: Request, caller: Principal, repository: Repository) -> dict[str, Any]:
        return json_response(200, operational_metrics(repository), request.request_id)


def _scan_response(scan: ScanRecord) -> dict[str, Any]:
    return scan.model_dump(mode="json")


def _case_response(case: CaseRecord) -> dict[str, Any]:
    return case.model_dump(mode="json", exclude={"accountTokens", "embedding"})


def _build_application() -> Application:
    import boto3
    from botocore.config import Config

    from backend.repositories.aws import AwsRepository

    def client(service: str, read_timeout: int) -> Any:
        return boto3.client(service, config=Config(connect_timeout=2, read_timeout=read_timeout, retries={"max_attempts": 2}))

    secrets, events = client("secretsmanager", 3), client("events", 3)

    def secret(variable: str) -> bytes:
        return str(secrets.get_secret_value(SecretId=os.environ[variable])["SecretString"]).encode()

    def start_scan(workspace: str, scan_id: str) -> None:
        entry = {
            "EventBusName": os.environ["EVENT_BUS_NAME"],
            "Source": "trustgraph.scans",
            "DetailType": "ScanRequested",
            "Detail": json.dumps({"scanId": scan_id, "workspace": workspace}),
        }
        if events.put_events(Entries=[entry])["FailedEntryCount"]:
            raise RuntimeError("EventBridge rejected the scan request")

    model_id = os.environ.get("BEDROCK_MODEL_ID", "")
    return Application(
        AwsRepository(os.environ["TABLE_NAME"], os.environ["ARTIFACT_BUCKET"]),
        token_secret=secret("TOKENIZATION_SECRET_REFERENCE"),
        webhook_secret=secret("WEBHOOK_SECRET_REFERENCE"),
        start_scan=start_scan,
        guest_scans_per_day=int(os.environ["GUEST_SCANS_PER_DAY"]),
        chat_client=client("bedrock-runtime", 10) if model_id else None,
        chat_model_id=model_id,
    )


_application: Application | None = None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    global _application
    if _application is None:
        _application = _build_application()
    return _application.handle(event)
