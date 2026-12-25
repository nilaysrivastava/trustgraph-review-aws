#!/usr/bin/env python3
"""Deterministic local HTTP adapter for browser-to-backend integration tests only."""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from backend.functions.api.app import Application
from backend.functions.health.app import handler as health_handler
from backend.repositories.memory import InMemoryRepository
from backend.services.scans import ScanPipeline
from model_pipeline.analysis import analyze
from model_pipeline.serving import RiskModel

REPOSITORY = InMemoryRepository()
MODEL = RiskModel()


def start_scan(workspace: str, scan_id: str) -> None:
    """Run the real pipeline on a thread, slowly enough for the browser to observe each stored state."""

    def run() -> None:
        pipeline = ScanPipeline(REPOSITORY.for_workspace(workspace))
        time.sleep(0.6)
        pipeline.prepare(scan_id)
        time.sleep(1.0)
        pipeline.run(scan_id, lambda events, history: analyze(MODEL, events, history))

    threading.Thread(target=run, daemon=True).start()


APPLICATION = Application(
    REPOSITORY,
    token_secret=b"local-browser-test-tokenization-key",
    webhook_secret=b"local-browser-test-webhook-key",
    start_scan=start_scan,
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
            # Development only: the browser's test session names its own user, which allows trying two reviewers.
            user = authorization.removeprefix("Bearer test-access-token:")
            claims = {"sub": user, "cognito:groups": "[analyst]"} if user and user != authorization else {}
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
