from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from typing import Any

ANALYST = "analyst"  # may scan, ask about and decide cases
AUDITOR = "auditor"  # may read cases and the audit trail, but never change anything
GUEST_SECONDS = 86_400


class AuthenticationError(ValueError):
    pass


class PermissionDenied(ValueError):
    pass


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]
    workspace: str = ""  # whose records this caller may touch: empty for staff, a random ID for one guest

    def require(self, *allowed: str) -> None:
        if not self.roles.intersection(allowed):
            raise PermissionDenied("Your role does not allow this action")


def principal(event: dict[str, Any]) -> Principal:
    """Staff. API Gateway has already verified the Cognito token behind these claims."""
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise AuthenticationError("A Cognito reviewer identity is required")
    groups = claims.get("cognito:groups", "")
    # HTTP APIs flatten array claims to a string such as "[analyst auditor]".
    names = groups if isinstance(groups, list) else str(groups).strip("[]").replace(",", " ").split()
    return Principal(subject, frozenset(map(str, names)))


def guest_key(secret: bytes) -> bytes:
    """A separate signing key derived from the tokenization secret, so neither kind of output says anything about the other."""
    return hmac.new(secret, b"trustgraph guest session signing key", hashlib.sha256).digest()


def _signature(key: bytes, payload: str) -> str:
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()


def open_guest_session(key: bytes, now: int) -> dict[str, Any]:
    """A new empty workspace for one day. Two reviewers, so a visitor can try the rule that nobody overturns their own decision."""
    workspace, expires = secrets.token_hex(16), now + GUEST_SECONDS
    payloads = {f"guest-reviewer-{number}": f"guest.{workspace}.{number}.{expires}" for number in (1, 2)}
    reviewers = [{"id": name, "token": f"{payload}.{_signature(key, payload)}"} for name, payload in payloads.items()]
    return {"expiresAt": expires, "reviewers": reviewers}


def guest_principal(authorization: str, key: bytes, now: int) -> Principal:
    """The workspace comes only from a token this API signed. Nothing else in a request can choose it."""
    match = re.fullmatch(r"Bearer (guest\.([0-9a-f]{32})\.([12])\.([0-9]{10}))\.([0-9a-f]{64})", authorization)
    if not match or not hmac.compare_digest(_signature(key, match[1]), match[5]) or int(match[4]) <= now:
        raise AuthenticationError("A valid guest session is required")
    return Principal(f"guest-reviewer-{match[3]}", frozenset({ANALYST}), workspace=match[2])
