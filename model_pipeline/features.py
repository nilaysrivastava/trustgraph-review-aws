from __future__ import annotations

import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from model_pipeline.projection import Edge, Projection

SCHEMA_PATH = Path(__file__).parent / "contracts" / "feature_schema.v1.json"


def feature_names() -> tuple[str, ...]:
    contract = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return tuple(item["name"] for item in contract["features"])


def normalize(rows: dict[str, list[float]], statistics: dict[str, Any]) -> dict[str, list[float]]:
    return {
        node: [(value - statistics["mean"][index]) / statistics["standardDeviation"][index] for index, value in enumerate(row)]
        for node, row in rows.items()
    }


def build_features(projection: Projection) -> dict[str, list[float]]:
    adjacency: dict[str, set[str]] = {node: set() for node in projection.nodes}
    incident: dict[str, list[Edge]] = defaultdict(list)
    for edge in projection.edges:
        adjacency[edge.source].add(edge.target)
        adjacency[edge.target].add(edge.source)
        incident[edge.source].append(edge)
        incident[edge.target].append(edge)

    component_for: dict[str, set[str]] = {}
    for root in projection.nodes:
        if root in component_for:
            continue
        found: set[str] = set()
        queue = deque([root])
        while queue:
            node = queue.popleft()
            if node in found:
                continue
            found.add(node)
            queue.extend(adjacency[node] - found)
        for node in found:
            component_for[node] = found

    rows: dict[str, list[float]] = {}
    for node in projection.nodes:
        neighbors = adjacency[node]
        component = component_for[node]
        component_edges = sum(1 for edge in projection.edges if edge.source in component and edge.target in component)
        possible = len(component) * (len(component) - 1) / 2
        neighbor_links = sum(1 for a, b in combinations_sorted(neighbors) if b in adjacency[a])
        neighbor_possible = len(neighbors) * (len(neighbors) - 1) / 2
        events = projection.events_by_account[node]
        row = [
            float(len(neighbors)),
            float(sum(edge.weight for edge in incident[node])),
            float(sum("device" in edge.shared_types for edge in incident[node])),
            float(sum("card" in edge.shared_types for edge in incident[node])),
            float(sum("ip" in edge.shared_types for edge in incident[node])),
            float(sum("beneficiary" in edge.shared_types for edge in incident[node])),
            float(len(component)),
            float(component_edges / possible if possible else 0.0),
            float(neighbor_links / neighbor_possible if neighbor_possible else 0.0),
            float(len(events)),
            float(sum(float(event["amountPaise"]) for event in events) / len(events)),
        ]
        if len(row) != len(feature_names()):
            raise ValueError("Feature builder does not match the versioned schema")
        rows[node] = row
    return rows


def combinations_sorted(values: set[str]) -> list[tuple[str, str]]:
    ordered = sorted(values)
    return [(ordered[i], ordered[j]) for i in range(len(ordered)) for j in range(i + 1, len(ordered))]
