from __future__ import annotations

import hashlib
import hmac
import time


class WebhookError(ValueError):
    pass


def sign(secret: bytes, *, timestamp: str, event_id: str, body: bytes) -> str:
    """The event ID is signed too. Otherwise a captured request could be replayed under a fresh ID."""
    return hmac.new(secret, f"{timestamp}.{event_id}.".encode() + body, hashlib.sha256).hexdigest()


def verify(
    *, body: bytes, signature: str, timestamp: str, event_id: str, secret: bytes, now: int | None = None, tolerance_seconds: int = 300
) -> None:
    if not 1 <= len(event_id) <= 128 or "." in event_id:
        raise WebhookError("A webhook event ID of 1 to 128 characters without dots is required")
    try:
        sent_at = int(timestamp)
    except ValueError as error:
        raise WebhookError("Invalid webhook timestamp") from error
    if abs((int(time.time()) if now is None else now) - sent_at) > tolerance_seconds:
        raise WebhookError("Webhook timestamp is outside the replay window")
    expected = sign(secret, timestamp=timestamp, event_id=event_id, body=body)
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        raise WebhookError("Webhook signature is invalid")
