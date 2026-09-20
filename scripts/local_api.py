#!/usr/bin/env python3
"""Deterministic local HTTP adapter for browser-to-backend integration tests only."""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from backend.domain.models import ScanRecord
from backend.functions.api.app import Application
from backend.functions.health.app import handler as health_handler
from backend.repositories.memory import InMemoryRepository


class LocalApplication(Application):
    """Run the real scan service asynchronously so browser polling observes server state."""

    def _dispatch(self, scan: ScanRecord, sanitized: list[dict[str, Any]]) -> ScanRecord:
        thread = threading.Thread(target=self._process, args=(scan.scanId, sanitized), daemon=True)
        thread.start()
        return scan

    def _process(self, scan_id: str, sanitized: list[dict[str, Any]]) -> None:
        time.sleep(0.25)
        scan = self.repository.get_scan(scan_id)
        if scan is None:
            return
        self.repository.put_scan(scan.model_copy(update={"status": "running", "stage": "validate"}))
        time.sleep(1.0)
        self.scans.process(scan_id, sanitized)


APPLICATION = LocalApplication(
    InMemoryRepository(),
    token_secret=b"local-browser-test-tokenization-key",
    webhook_secret=b"local-browser-test-webhook-key",
)
ALLOWED_ORIGIN = "http://127.0.0.1:3100"


class Handler(BaseHTTPRequestHandler):
    server_version = "TrustGraphLocalTest/1"

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self._cors_headers()
        self.send_header("access-control-allow-methods", "GET,POST,OPTIONS")
        self.send_header("access-control-allow-headers", "authorization,content-type,x-request-id,x-idempotency-key")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch()

    def log_message(self, format: str, *args: object) -> None:
        del format, args

    def _dispatch(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path == "/health":
            response = health_handler({}, None)
        else:
            authorization = self.headers.get("authorization", "")
            claims = {"sub": "local-test-reviewer"} if authorization == "Bearer test-access-token" else {}
            length = int(self.headers.get("content-length", "0"))
            body = self.rfile.read(length).decode("utf-8") if length else None
            response = APPLICATION.handle(
                {
                    "rawPath": parsed.path,
                    "requestContext": {"http": {"method": self.command}, "authorizer": {"jwt": {"claims": claims}}},
                    "headers": {key.lower(): value for key, value in self.headers.items()},
                    "queryStringParameters": {key: values[-1] for key, values in parse_qs(parsed.query).items()} or None,
                    "body": body,
                }
            )
        payload = response["body"].encode("utf-8")
        self.send_response(int(response["statusCode"]))
        self._cors_headers()
        for key, value in response.get("headers", {}).items():
            self.send_header(key, value)
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            # Expected when the frontend aborts an obsolete request during navigation.
            return

    def _cors_headers(self) -> None:
        origin = self.headers.get("origin")
        if origin == ALLOWED_ORIGIN:
            self.send_header("access-control-allow-origin", origin)
            self.send_header("vary", "origin")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3001)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(json.dumps({"service": "trustgraph-local-test-api", "host": args.host, "port": args.port}), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
