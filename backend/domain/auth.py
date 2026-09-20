from __future__ import annotations

from typing import Any


class AuthenticationError(ValueError):
    pass


def reviewer_identity(event: dict[str, Any]) -> str:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    reviewer = claims.get("sub")
    if not isinstance(reviewer, str) or not reviewer:
        raise AuthenticationError("A Cognito reviewer identity is required")
    return reviewer
