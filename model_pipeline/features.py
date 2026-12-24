"""One feature builder, shared by training and serving, so the two cannot drift apart."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import numpy as np
from numpy.typing import NDArray

from model_pipeline.graph import RELATIONS, STRONG_RELATIONS, AccountGraph

FloatArray = NDArray[np.float64]

BURST_SECONDS = 600
OWN_FEATURES = (
    "log_event_count",
    "log_distinct_devices",
    "log_distinct_cards",
    "log_distinct_beneficiaries",
    "log_mean_amount",
    "amount_variation",
    "log_active_hours",
)
GRAPH_FEATURES = (
    *(f"log_co_users_{relation}" for relation in RELATIONS),
    "strong_relations_shared",
    "max_pair_overlap",
    "shared_burst_rate",
)
FEATURES = OWN_FEATURES + GRAPH_FEATURES


def _epoch(value: Any) -> float:
    return datetime.fromisoformat(str(value)).timestamp()


def _own_features(events: Sequence[Mapping[str, Any]]) -> list[float]:
    amounts = [float(event["amountPaise"]) for event in events]
    times = [_epoch(event["occurredAt"]) for event in events]
    mean = sum(amounts) / len(amounts)
    deviation = math.sqrt(sum((amount - mean) ** 2 for amount in amounts) / len(amounts))

    def distinct(relation: str) -> float:
        return math.log1p(len({event[f"{relation}Token"] for event in events if event.get(f"{relation}Token")}))

    return [
        math.log1p(len(events)),
        distinct("device"),
        distinct("card"),
        distinct("beneficiary"),
        math.log1p(mean / 100),
        deviation / mean if mean else 0.0,
        math.log1p((max(times) - min(times)) / 3600),
    ]


def _burst_rates(graph: AccountGraph, by_account: Mapping[str, Sequence[Mapping[str, Any]]], exclude: frozenset[str]) -> FloatArray:
    """Share of an account's events that fall within ten minutes of another account using the same strong identifier."""
    timelines: dict[tuple[str, str], list[tuple[float, int, int]]] = defaultdict(list)
    for account, events in by_account.items():
        for number, event in enumerate(events):
            for relation in STRONG_RELATIONS:
                token = event.get(f"{relation}Token")
                if token and relation not in exclude:
                    timelines[(relation, str(token))].append((_epoch(event["occurredAt"]), graph.index[account], number))
    bursty: set[tuple[int, int]] = set()
    for timeline in timelines.values():
        timeline.sort()
        for left, right in zip(timeline, timeline[1:], strict=False):
            if left[1] != right[1] and right[0] - left[0] <= BURST_SECONDS:
                bursty.update({(left[1], left[2]), (right[1], right[2])})
    counts = np.zeros(len(graph.accounts))
    for account_index, _ in bursty:
        counts[account_index] += 1
    return counts / np.array([len(by_account[account]) for account in graph.accounts], dtype=np.float64)


def build_features(events: Sequence[Mapping[str, Any]], graph: AccountGraph, exclude: frozenset[str] = frozenset()) -> FloatArray:
    """Return one row per account in `graph.accounts` order and one column per name in FEATURES.

    `exclude` answers "what if they had not shared this?": it hides sharing but keeps each account's own activity.
    """
    by_account: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for event in events:
        by_account[str(event["accountToken"])].append(event)

    size = len(graph.accounts)
    own = np.array([_own_features(by_account[account]) for account in graph.accounts], dtype=np.float64)
    co_users = np.zeros((size, len(RELATIONS)))
    for column, relation in enumerate(RELATIONS):
        edges = graph.relations[relation]
        if len(edges.account):
            co_users[:, column] = np.bincount(edges.account, weights=edges.degree[edges.token] - 1, minlength=size)
    strong = (co_users[:, : len(STRONG_RELATIONS)] > 0).sum(axis=1)
    overlap = np.zeros(size)
    for (left, right), shared in graph.pair_links.items():
        overlap[left] = max(overlap[left], len(shared))
        overlap[right] = max(overlap[right], len(shared))
    rows = np.column_stack([own, np.log1p(co_users), strong, overlap, _burst_rates(graph, by_account, exclude)])
    if rows.shape[1] != len(FEATURES):
        raise ValueError("Feature builder does not match the versioned schema")
    return rows
