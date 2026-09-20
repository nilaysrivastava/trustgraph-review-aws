from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations
from typing import Any

TOKEN_FIELDS = ("deviceToken", "cardToken", "ipToken", "beneficiaryToken")


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    weight: int
    shared_types: tuple[str, ...]


@dataclass(frozen=True)
class Projection:
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]
    events_by_account: dict[str, tuple[dict[str, Any], ...]]


def project_accounts(events: Iterable[dict[str, Any]]) -> Projection:
    by_identifier: dict[tuple[str, str], set[str]] = defaultdict(set)
    events_by_account: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        account = str(event["accountToken"])
        events_by_account[account].append(event)
        for field in TOKEN_FIELDS:
            token = event.get(field)
            if token:
                by_identifier[(field, str(token))].add(account)

    shared: dict[tuple[str, str], set[str]] = defaultdict(set)
    weights: dict[tuple[str, str], int] = defaultdict(int)
    for (field, _token), accounts in by_identifier.items():
        for left, right in combinations(sorted(accounts), 2):
            shared[(left, right)].add(field.removesuffix("Token"))
            weights[(left, right)] += 1

    edges = tuple(Edge(left, right, weights[(left, right)], tuple(sorted(types))) for (left, right), types in sorted(shared.items()))
    frozen_events = {key: tuple(value) for key, value in events_by_account.items()}
    return Projection(tuple(sorted(events_by_account)), edges, frozen_events)
