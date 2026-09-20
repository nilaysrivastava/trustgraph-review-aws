from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any

SENSITIVE_KEYS = {
    "accountAlias",
    "email",
    "contact",
    "deviceId",
    "cardFingerprint",
    "ip",
    "vpa",
    "beneficiaryAlias",
}
TOKEN_FIELDS = {
    "accountAlias": "accountToken",
    "email": "emailToken",
    "contact": "contactToken",
    "deviceId": "deviceToken",
    "cardFingerprint": "cardToken",
    "ip": "ipToken",
    "vpa": "vpaToken",
    "beneficiaryAlias": "beneficiaryToken",
}


def normalize_identifier(value: str) -> str:
    return " ".join(value.strip().lower().split())


def tokenize(value: str, secret: bytes) -> str:
    return hmac.new(secret, normalize_identifier(value).encode("utf-8"), hashlib.sha256).hexdigest()


def sanitize_event(event: dict[str, Any], secret: bytes) -> dict[str, Any]:
    output = {key: value for key, value in event.items() if key not in SENSITIVE_KEYS and value is not None}
    for source, target in TOKEN_FIELDS.items():
        value = event.get(source)
        if value:
            output[target] = tokenize(str(value), secret)
    return output


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: "[REDACTED]" if key in SENSITIVE_KEYS else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"[\w.+-]+@[\w.-]+", "[REDACTED_EMAIL]", value)
        value = re.sub(r"\b(?:192\.0\.2|198\.51\.100|203\.0\.113)\.\d{1,3}\b", "[REDACTED_IP]", value)
    return value
