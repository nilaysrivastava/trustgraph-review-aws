from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ANALYST = "analyst"  # may scan, ask about and decide cases
AUDITOR = "auditor"  # may read cases and the audit trail, but never change anything


class AuthenticationError(ValueError):
    pass


class PermissionDenied(ValueError):
    pass


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]

    def require(self, *allowed: str) -> None:
        if not self.roles.intersection(allowed):
            raise PermissionDenied("Your role does not allow this action")


def principal(event: dict[str, Any]) -> Principal:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise AuthenticationError("A Cognito reviewer identity is required")
    groups = claims.get("cognito:groups", "")
    # HTTP APIs flatten array claims to a string such as "[analyst auditor]".
    names = groups if isinstance(groups, list) else str(groups).strip("[]").replace(",", " ").split()
    return Principal(subject, frozenset(map(str, names)))
