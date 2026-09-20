from __future__ import annotations

from collections import defaultdict
from typing import Any


def split_components(dataset: dict[str, Any]) -> dict[str, set[str]]:
    """Hold out complete replicas: 0-1 train, 2 validation, 3 test."""
    splits: dict[str, set[str]] = {"train": set(), "validation": set(), "test": set()}
    for component in dataset["componentPatterns"]:
        replica = int(component.rsplit("-", 1)[1])
        splits["train" if replica < 2 else "validation" if replica == 2 else "test"].add(component)
    return splits


def events_for_components(events: list[dict[str, Any]], components: set[str]) -> list[dict[str, Any]]:
    return [event for event in events if event["componentId"] in components]


def assert_isolated(dataset: dict[str, Any], splits: dict[str, set[str]]) -> None:
    memberships: dict[str, set[str]] = defaultdict(set)
    for split_name, components in splits.items():
        for event in events_for_components(dataset["events"], components):
            memberships[event["accountAlias"]].add(split_name)
    if any(len(value) != 1 for value in memberships.values()):
        raise ValueError("An account or label crosses component splits")
    if any(splits[a] & splits[b] for a in splits for b in splits if a != b):
        raise ValueError("A component crosses splits")
