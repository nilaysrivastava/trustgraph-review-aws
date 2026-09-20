from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from model_pipeline import SEED

PATTERNS = ("normal", "cycle", "fan_out", "dense_collusion", "shared_device")


def generate_dataset(seed: int = SEED, components_per_pattern: int = 4) -> dict[str, Any]:
    """Create only fictional events using RFC 5737 IP space and .example domains."""
    rng = random.Random(seed)
    events: list[dict[str, Any]] = []
    labels: dict[str, int] = {}
    component_patterns: dict[str, str] = {}
    started = datetime(2026, 1, 1, tzinfo=UTC)
    event_no = 0

    def add(component: str, pattern: str, account: str, identifiers: dict[str, str]) -> None:
        nonlocal event_no
        event_no += 1
        octet = 1 + (event_no % 250)
        event = {
            "eventId": f"syn-{event_no:04d}",
            "componentId": component,
            "occurredAt": (started + timedelta(minutes=event_no)).isoformat().replace("+00:00", "Z"),
            "accountAlias": account,
            "email": f"{account}@accounts.example",
            "amountPaise": rng.randint(1_000, 900_000),
            "currency": "INR",
            "deviceId": identifiers.get("device", f"device-{component}-{account}"),
            "cardFingerprint": identifiers.get("card", f"card-{component}-{account}"),
            "ip": identifiers.get("ip", f"198.51.100.{octet}"),
            "beneficiaryAlias": identifiers.get("beneficiary", f"beneficiary-{component}-{account}"),
        }
        events.append(event)
        labels[account] = 0 if pattern == "normal" else 1
        component_patterns[component] = pattern

    for pattern in PATTERNS:
        for replica in range(components_per_pattern):
            component = f"cmp-{pattern}-{replica}"
            accounts = [f"acct-{pattern}-{replica}-{i}" for i in range(5)]
            for index, account in enumerate(accounts):
                identifiers: dict[str, str] = {}
                if pattern == "cycle":
                    # Every adjacent pair shares one synthetic card, closing the ring.
                    for card in (f"cycle-card-{replica}-{index}", f"cycle-card-{replica}-{(index - 1) % 5}"):
                        add(component, pattern, account, {"card": card})
                    continue
                if pattern == "fan_out":
                    identifiers["beneficiary"] = f"fan-hub-{replica}" if index else f"fan-center-{replica}"
                    if index == 0:
                        for leaf in range(1, 5):
                            add(component, pattern, account, {"device": f"fan-device-{replica}-{leaf}"})
                        continue
                    identifiers["device"] = f"fan-device-{replica}-{index}"
                elif pattern == "dense_collusion":
                    identifiers.update(
                        device=f"dense-device-{replica}",
                        card=f"dense-card-{replica}",
                        beneficiary=f"dense-beneficiary-{replica}",
                    )
                elif pattern == "shared_device":
                    identifiers["device"] = f"shared-device-{replica}"
                add(component, pattern, account, identifiers)

    return {
        "datasetVersion": "synthetic-v1",
        "seed": seed,
        "events": events,
        "labels": labels,
        "componentPatterns": component_patterns,
    }


def write_dataset(path: Path, seed: int = SEED) -> None:
    path.write_text(json.dumps(generate_dataset(seed), indent=2, sort_keys=True) + "\n", encoding="utf-8")
