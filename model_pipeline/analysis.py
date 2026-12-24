"""Turn account scores into reviewable rings with evidence. Runs inside the inference image."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from itertools import combinations
from typing import Any

import numpy as np

from model_pipeline.contract import PAIR_LINK_CAP, RELATIONS, STRONG_RELATIONS
from model_pipeline.features import FEATURES, FloatArray
from model_pipeline.graph import AccountGraph, token_members
from model_pipeline.serving import NDArrayBool as Mask
from model_pipeline.serving import RiskModel, Scored

MAX_LINKS = 2_000
MIN_ACCOUNTS_FOR_DRIFT = 100
MIN_NOVEL_RING = 3  # two people sharing a phone is ordinary life, not a finding
LABELS = {
    "device": "device",
    "card": "card",
    "vpa": "UPI ID",
    "contact": "phone number",
    "email": "email address",
    "ip": "IP address",
    "beneficiary": "payee",
}


def population_stability_index(expected: Sequence[float], scores: FloatArray) -> float:
    """Score drift against the held-out test distribution. Above 0.2 is conventionally worth investigating."""
    observed = np.histogram(scores, np.linspace(0, 1, len(expected) + 1))[0] / len(scores)
    reference = np.maximum(np.asarray(expected), 1e-3)
    observed = np.maximum(observed, 1e-3)
    return float(np.sum((observed - reference) * np.log(observed / reference)))


def _links(graph: AccountGraph, flagged: Mask, *, small_networks: bool = False) -> dict[tuple[int, int], dict[str, int]]:
    """Account pairs joined by something meaningful, with the number of shared identifiers per type.

    A device, card, UPI ID, phone or email always joins its users. An IP address or payee is shared by strangers all
    the time, so it joins them only when at least half of its users are flagged. `small_networks` also shows IP
    addresses with up to five users (homes), which helps a reader but never merges rings.
    """
    links: dict[tuple[int, int], dict[str, int]] = {}
    for relation, edges in graph.relations.items():
        for users in token_members(edges).values():
            if len(users) > PAIR_LINK_CAP[relation]:
                continue
            suspicious = 2 * int(flagged[users].sum()) >= len(users)
            home = small_networks and relation == "ip" and len(users) <= 5
            if relation in STRONG_RELATIONS or suspicious or home:
                for pair in combinations(users, 2):
                    shared = links.setdefault(pair, {})
                    shared[relation] = shared.get(relation, 0) + 1
    return links


def _rings(graph: AccountGraph, flagged: Mask) -> list[list[int]]:
    """Connected components of flagged accounts (union-find)."""
    parent = {int(index): int(index) for index in np.flatnonzero(flagged)}

    def root(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for left, right in _links(graph, flagged):
        if left in parent and right in parent:
            parent[root(left)] = root(right)
    groups: dict[int, list[int]] = {}
    for node in parent:
        groups.setdefault(root(node), []).append(node)
    return sorted(groups.values(), key=lambda members: (-len(members), members))


def reviewable_rings(scored: Scored) -> list[list[int]]:
    return [ring for ring in _rings(scored.graph, scored.flagged) if scored.known[ring].any() or len(ring) >= MIN_NOVEL_RING]


def _sharing(graph: AccountGraph, ring: set[int]) -> dict[str, dict[str, int]]:
    result = {}
    for relation in RELATIONS:
        edges = graph.relations[relation]
        inside = {token: ring.intersection(users) for token, users in token_members(edges).items() if len(users) <= PAIR_LINK_CAP[relation]}
        inside = {token: users for token, users in inside.items() if len(users) >= 2}
        if inside:
            result[relation] = {
                "accounts": len(set().union(*inside.values())),
                "identifiers": len(inside),
                "widestUse": int(max(edges.degree[token] for token in inside)),
            }
    return result


def _pattern(size: int, sharing: Mapping[str, Mapping[str, int]]) -> str:
    if size == 1:
        return "single_account"
    common = [relation for relation, detail in sharing.items() if detail["accounts"] >= size / 2]
    strong = [relation for relation in common if relation in STRONG_RELATIONS]
    if len(strong) >= 2:
        return "multi_identifier_ring"
    if strong:
        return {"device": "device_ring", "card": "card_ring"}.get(strong[0], "identity_ring")
    return "payee_ring" if "beneficiary" in common else "loose_links"


def _evidence(
    members: list[int], sharing: Mapping[str, Mapping[str, int]], scored: Scored, without: Mapping[str, FloatArray]
) -> list[dict[str, Any]]:
    size, evidence = len(members), []
    for relation, detail in sharing.items():
        label, count = LABELS[relation], detail["identifiers"]
        noun = f"the same {label}" if count == 1 else f"{count} {label}{'es' if label.endswith('s') else 's'}"
        claim = (
            f"{detail['accounts']} of {size} accounts share {noun}; the widest is used by {detail['widestUse']} accounts in this window."
        )
        evidence.append({"claim": claim, "sourceType": "shared_identifier", "attributes": {"relation": relation, **detail}})
    before = float(scored.scores[members].mean())
    drops = sorted(((before - float(scores[members].mean()), relation) for relation, scores in without.items()), reverse=True)
    for drop, relation in drops[:3]:
        if drop >= 0.02:
            claim = f"Hiding {LABELS[relation]} links lowers the average model score from {before:.0%} to {before - drop:.0%}."
            attributes = {"relation": relation, "scoreBefore": round(before, 4), "scoreWithout": round(before - drop, 4)}
            evidence.append({"claim": claim, "sourceType": "model_counterfactual", "attributes": attributes})
    burst = float(scored.features[members, FEATURES.index("shared_burst_rate")].mean())
    if burst > 0:
        claim = f"{burst:.0%} of payments happened within ten minutes of another account using the same identifier."
        evidence.append({"claim": claim, "sourceType": "activity_timing", "attributes": {"burstRate": round(burst, 4)}})
    if scored.novel[members].any():
        claim = "This sharing structure is rarer than that of 99.5% of legitimate accounts, whether or not it matches a known fraud type."
        attributes = {"novelAccounts": int(scored.novel[members].sum())}
        evidence.append({"claim": claim, "sourceType": "novelty_detector", "attributes": attributes})
    if "ip" in sharing and not any(relation in sharing for relation in STRONG_RELATIONS):
        claim = "Caution: homes, offices and mobile carriers put unrelated people behind one IP address."
        evidence.append({"claim": claim, "sourceType": "caution", "attributes": {"relation": "ip"}})
    if not evidence:
        claim = "No single shared identifier explains this score; it comes from the account's own activity and weak links together."
        evidence.append({"claim": claim, "sourceType": "account_activity", "attributes": {"score": round(before, 4)}})
    return evidence


def analyze(model: RiskModel, events: Sequence[Mapping[str, Any]], history: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """Score `events` in the context of `history`. Only rings that touch the current batch are returned."""
    if not events:
        raise ValueError("At least one event is required")
    window = [*events, *history]
    scored = model.score(window)
    graph = scored.graph
    current = {graph.index[str(event["accountToken"])] for event in events}
    rings = [ring for ring in reviewable_rings(scored) if current.intersection(ring)]
    without = {relation: model.without_relation(window, relation) for relation in RELATIONS} if rings else {}

    aliases = {}
    counters = {"account": 0, "history": 0}
    for position in range(len(graph.accounts)):
        kind = "account" if position in current else "history"
        counters[kind] += 1
        aliases[position] = f"{kind}-{counters[kind]:03d}"

    ring_of = {member: number for number, ring in enumerate(rings) for member in ring}
    links_shown = _links(graph, scored.flagged, small_networks=True)
    ranked = sorted(links_shown.items(), key=lambda item: (not {item[0][0], item[0][1]} <= ring_of.keys(), -len(item[1]), item[0]))
    links = [
        {"source": aliases[left], "target": aliases[right], "weight": sum(shared.values()), "sharedTypes": sorted(shared)}
        for (left, right), shared in ranked[:MAX_LINKS]
    ]
    output_rings = []
    for ring in rings:
        members = sorted(ring, key=lambda member: (-scored.scores[member], member))
        sharing = _sharing(graph, set(members))
        output_rings.append(
            {
                "tokens": [graph.accounts[member] for member in members],
                "members": [aliases[member] for member in members],
                "score": float(scored.scores[members].max()),
                "detection": "known_pattern" if scored.known[members].any() else "novel_structure",
                "pattern": _pattern(len(members), sharing),
                "evidence": _evidence(members, sharing, scored, without),
                "embedding": [round(float(value), 6) for value in scored.embeddings[members].mean(axis=0)],
            }
        )
    drift = (
        population_stability_index(model.bundle.metadata["referenceScores"], scored.scores)
        if len(graph.accounts) >= MIN_ACCOUNTS_FOR_DRIFT
        else None
    )
    return {
        "modelVersion": model.bundle.model_version,
        "accounts": [
            {
                "id": aliases[position],
                "score": float(scored.scores[position]),
                "ring": ring_of.get(position),
                "status": ("high_risk" if scored.scores[position] >= 0.5 else "review") if position in ring_of else "normal",
            }
            for position in range(len(graph.accounts))
        ],
        "links": links,
        "linksOmitted": max(0, len(ranked) - MAX_LINKS),
        "rings": output_rings,
        "scoreDrift": None if drift is None or math.isnan(drift) else drift,
    }
