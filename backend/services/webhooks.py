from __future__ import annotations

import hashlib
import hmac
import time

from backend.repositories.base import Repository


class WebhookError(ValueError):
    pass


def verify_and_claim(
    repository: Repository,
    *,
    body: bytes,
    signature: str,
    timestamp: str,
    event_id: str,
    secret: bytes,
    now_epoch: int | None = None,
    tolerance_seconds: int = 300,
) -> None:
    now_value = int(time.time()) if now_epoch is None else now_epoch
    if not event_id or len(event_id) > 128:
        raise WebhookError("A bounded webhook event ID is required")
    try:
        timestamp_value = int(timestamp)
    except ValueError as error:
        raise WebhookError("Invalid webhook timestamp") from error
    if abs(now_value - timestamp_value) > tolerance_seconds:
        raise WebhookError("Webhook timestamp is outside the replay window")
    expected = hmac.new(secret, timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise WebhookError("Webhook signature is invalid")
    if not repository.claim_idempotency(event_id, now_value + 86_400):
        raise WebhookError("Webhook event is a replay or duplicate")
