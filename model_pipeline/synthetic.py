"""Synthetic payment worlds with innocent sharing, camouflaged rings, and fraud that leaves no graph trace.

Every world is an independent draw, so train, validation and test never share an account, identifier or ring.
Identifiers are fictional: `.example` domains and RFC 5737 / RFC 6598 address space only.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

BENIGN_SCENARIOS = ("individual", "family", "shared_workplace", "assisted_shop", "small_business")
FRAUD_SCENARIOS = ("device_farm", "card_ring", "mule_fan_in", "synthetic_identity", "dense_collusion", "lone_actor")

# Target shares of *accounts*. Groups differ in size, so the draw divides by mean group size.
_BENIGN_SHARES = {"individual": 0.42, "family": 0.24, "shared_workplace": 0.16, "assisted_shop": 0.09, "small_business": 0.09}
_FRAUD_SHARES = {
    "device_farm": 0.20,
    "card_ring": 0.20,
    "mule_fan_in": 0.18,
    "synthetic_identity": 0.18,
    "dense_collusion": 0.16,
    "lone_actor": 0.08,
}
_MEAN_RING_SIZE = 6.0
_BENIGN_SIZES = {"individual": (1, 1), "family": (2, 5), "shared_workplace": (6, 30), "assisted_shop": (4, 16), "small_business": (3, 8)}
_WINDOW = timedelta(days=7)
_START = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class World:
    events: list[dict[str, Any]] = field(default_factory=list)
    labels: dict[str, int] = field(default_factory=dict)
    scenario: dict[str, str] = field(default_factory=dict)
    group: dict[str, str] = field(default_factory=dict)


class _Builder:
    def __init__(self, seed: int, accounts: int) -> None:
        self.rng = random.Random(seed)
        self.prefix = f"w{seed}"
        self.world = World()
        self.groups = 0
        self.carrier_ips = [f"100.64.{index // 250}.{index % 250 + 1}" for index in range(max(2, accounts // 25))]
        self.merchants = [f"merchant-{index}" for index in range(40)]
        self.merchant_weights = [1 / (index + 1) for index in range(40)]

    def merchant(self) -> str:
        return self.rng.choices(self.merchants, self.merchant_weights)[0]

    def moment(self, center: datetime | None, spread_minutes: float) -> datetime:
        if center is None:
            return _START + self.rng.random() * _WINDOW
        return center + timedelta(minutes=self.rng.uniform(-spread_minutes, spread_minutes))

    def add_group(self, scenario: str, size: int) -> list[str]:
        self.groups += 1
        name = f"{self.prefix}-g{self.groups}"
        accounts = [f"{name}-a{index}" for index in range(size)]
        for account in accounts:
            self.world.labels[account] = int(scenario in FRAUD_SCENARIOS)
            self.world.scenario[account] = scenario
            self.world.group[account] = name
        return accounts

    def add_event(self, account: str, amount_rupees: float, when: datetime, shared: dict[str, str]) -> None:
        rng = self.rng
        own = {
            "deviceId": f"device-{account}-{int(rng.random() < 0.12)}",
            "cardFingerprint": f"card-{account}-{int(rng.random() < 0.2)}",
            "ip": rng.choice(self.carrier_ips) if rng.random() < 0.45 else f"home-ip-{account}",
            "vpa": f"{account}@upi.example",
            "contact": f"phone-{account}",
            "email": f"{account}@mail.example",
            "beneficiaryAlias": self.merchant() if rng.random() < 0.7 else f"payee-{account}-{rng.randint(0, 3)}",
        }
        # Real feeds are incomplete: any identifier can be missing from any event.
        for key in ("deviceId", "cardFingerprint", "vpa", "contact", "email"):
            if key not in shared and rng.random() < 0.25:
                own.pop(key)
        self.world.events.append(
            {
                "eventId": f"{self.prefix}-e{len(self.world.events)}",
                "occurredAt": when.isoformat(),
                "accountAlias": account,
                "amountPaise": max(100, int(amount_rupees * 100)),
                "currency": "INR",
                **own,
                **shared,
            }
        )

    def amount(self, median: float = 600.0, sigma: float = 1.1) -> float:
        return min(self.rng.lognormvariate(0, sigma) * median, 900_000.0)

    def event_count(self, mean: float = 4.0) -> int:
        return 1 + min(int(self.rng.expovariate(1 / (mean - 1))), 14)

    def benign(self, scenario: str) -> None:
        rng = self.rng
        accounts = self.add_group(scenario, rng.randint(*_BENIGN_SIZES[scenario]))
        name = self.world.group[accounts[0]]
        # Whether this particular household or shop shares each identifier at all.
        shares = {
            "family": {"ip": 0.9, "deviceId": 0.45, "cardFingerprint": 0.4, "contact": 0.3, "beneficiaryAlias": 0.5},
            "shared_workplace": {"ip": 0.95, "beneficiaryAlias": 0.6},
            "assisted_shop": {"deviceId": 0.95, "ip": 0.9, "beneficiaryAlias": 0.3},
            "small_business": {"cardFingerprint": 0.8, "deviceId": 0.4, "ip": 0.8, "beneficiaryAlias": 0.6, "email": 0.25},
        }.get(scenario, {})
        active = {key: f"{key}-{name}" for key, chance in shares.items() if rng.random() < chance}
        rate = rng.uniform(0.3, 0.85)
        opening = self.moment(None, 0) if scenario == "assisted_shop" and rng.random() < 0.6 else None
        for account in accounts:
            # Honest people also pay in short sprees, so a burst of activity alone must not give fraud away.
            spree = opening or (self.moment(None, 0) if rng.random() < 0.3 else None)
            for _ in range(self.event_count()):
                shared = {key: value for key, value in active.items() if rng.random() < rate}
                self.add_event(account, self.amount(), self.moment(spree, 240 if opening else 90), shared)

    def fraud(self, scenario: str) -> None:
        rng = self.rng
        size = 1 if scenario == "lone_actor" else min(3 + int(rng.expovariate(1 / 3.5)), 16)
        accounts = self.add_group(scenario, size)
        name = self.world.group[accounts[0]]
        pools = {
            "device_farm": {"deviceId": max(1, size // 5), "ip": 2},
            "card_ring": {"cardFingerprint": max(1, size // 3), "ip": 3},
            "mule_fan_in": {"beneficiaryAlias": 1, "vpa": max(1, size // 3)},
            "dense_collusion": {"deviceId": max(1, size // 6), "cardFingerprint": max(1, size // 5), "beneficiaryAlias": 1, "ip": 1},
            "synthetic_identity": {"contact": max(1, size // 4), "email": max(1, size // 4), "deviceId": max(1, size // 3)},
        }.get(scenario, {})
        # Camouflage: a careful ring rarely reuses its own infrastructure, a careless one does so constantly.
        exposure = rng.betavariate(2.2, 2.0)
        burst = self.moment(None, 0) if rng.random() < 0.55 else None
        median = 250.0 if scenario == "card_ring" else 1_100.0
        for account in accounts:
            for _ in range(self.event_count()):
                shared = {key: f"{key}-{name}-{rng.randrange(count)}" for key, count in pools.items() if rng.random() < exposure}
                self.add_event(account, self.amount(median), self.moment(burst, 90), shared)


def generate_world(seed: int, accounts: int | None = None, fraud_scenarios: tuple[str, ...] = FRAUD_SCENARIOS) -> World:
    """One self-contained batch of 120-360 accounts, about the size of one scan plus its history."""
    sizing = random.Random(seed * 7919)
    target = accounts or sizing.randint(120, 360)
    builder = _Builder(seed, target)
    fraud_weights = [_FRAUD_SHARES[name] / (1.0 if name == "lone_actor" else _MEAN_RING_SIZE) for name in fraud_scenarios]
    benign_weights = [_BENIGN_SHARES[name] / (sum(_BENIGN_SIZES[name]) / 2) for name in BENIGN_SCENARIOS]
    fraud_target = int(target * builder.rng.uniform(0.0, 0.14))
    while sum(builder.world.labels.values()) < fraud_target:
        builder.fraud(builder.rng.choices(fraud_scenarios, fraud_weights)[0])
    while len(builder.world.labels) < target:
        builder.benign(builder.rng.choices(BENIGN_SCENARIOS, benign_weights)[0])
    builder.world.events.sort(key=lambda event: (event["occurredAt"], event["eventId"]))
    return builder.world


def as_sanitized(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rename identifier fields to their token names. Tokenization is one-to-one, so graph and features are unchanged."""
    names = {
        "accountAlias": "accountToken",
        "deviceId": "deviceToken",
        "cardFingerprint": "cardToken",
        "ip": "ipToken",
        "vpa": "vpaToken",
        "contact": "contactToken",
        "email": "emailToken",
        "beneficiaryAlias": "beneficiaryToken",
    }
    return [{names.get(key, key): value for key, value in event.items()} for event in events]
