from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> str:
    """Fixed-width ISO timestamp, so string order in DynamoDB sort keys is time order."""
    return datetime.now(UTC).isoformat(timespec="microseconds")
