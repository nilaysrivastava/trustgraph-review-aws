from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
from collections.abc import Callable
from typing import Any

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
SENSITIVE_KEYS = frozenset(TOKEN_FIELDS)
TOKEN_KEY_VERSION = "k1"


def _text(value: str) -> str:
    return " ".join(value.strip().lower().split())


def _phone(value: str) -> str:
    """+91 98765 43210, 098765-43210 and 9876543210 are the same Indian mobile number."""
    if not re.fullmatch(r"[+\d\s().-]+", value):
        return _text(value)  # an opaque alias, whose letters matter
    digits = re.sub(r"\D", "", value)
    if len(digits) in {11, 12} and digits.startswith(("0", "91")) and digits[-10] in "6789":
        return digits[-10:]
    return digits or _text(value)


def _ip(value: str) -> str:
    """Canonical address. IPv6 is cut to its /64 because devices rotate the lower half every few hours."""
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        return _text(value)
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False).network_address)
    return str(address)


_NORMALIZERS: dict[str, Callable[[str], str]] = {"contact": _phone, "ip": _ip}


def tokenize(field: str, value: str, secret: bytes) -> str:
    """Keyed, field-separated token.

    HMAC, not a plain hash: phone numbers are few enough to brute-force without a secret. The field name is part
    of the message so an email and a UPI ID with the same text never look like the same identifier. The key version
    is visible so tokens can be rotated without silently mixing two keys.
    """
    normalized = _NORMALIZERS.get(field, _text)(value)
    digest = hmac.new(secret, f"{field}\x1f{normalized}".encode(), hashlib.sha256).hexdigest()
    return f"{TOKEN_KEY_VERSION}_{digest}"


def sanitize_event(event: dict[str, Any], secret: bytes) -> dict[str, Any]:
    output = {key: value for key, value in event.items() if key not in SENSITIVE_KEYS and value is not None}
    for source, target in TOKEN_FIELDS.items():
        value = event.get(source)
        if value and str(value).strip():
            output[target] = tokenize(source, str(value), secret)
    return output


_IDENTIFIER_PATTERNS = (
    (re.compile(r"[\w.+-]+@[\w.-]+"), "[REDACTED_ID]"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "[REDACTED_IP]"),
    (re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}(?![\w:])"), "[REDACTED_IP]"),
    (re.compile(r"\+?\d[\d\s-]{7,}\d"), "[REDACTED_NUMBER]"),
)


def redact_text(value: str) -> str:
    for pattern, replacement in _IDENTIFIER_PATTERNS:
        value = pattern.sub(replacement, value)
    return value


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: "[REDACTED]" if key in SENSITIVE_KEYS else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return redact_text(value) if isinstance(value, str) else value
