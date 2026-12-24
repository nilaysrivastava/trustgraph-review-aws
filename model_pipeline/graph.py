"""Account-identifier bipartite graph.

Accounts are linked *through* the identifiers they share instead of by materialising every account pair.
If k accounts share one identifier the pairwise projection needs k(k-1)/2 edges; this graph needs k.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations
from typing import Any

import numpy as np
from numpy.typing import NDArray

from model_pipeline.contract import PAIR_LINK_CAP, RELATIONS, STRONG_RELATIONS

__all__ = ["PAIR_LINK_CAP", "RELATIONS", "STRONG_RELATIONS", "AccountGraph", "RelationEdges", "build_graph", "token_members"]

IntArray = NDArray[np.int64]


@dataclass(frozen=True)
class RelationEdges:
    """Unique account-token incidences for one relation."""

    account: IntArray
    token: IntArray
    token_names: tuple[str, ...]
    degree: IntArray  # accounts per token


@dataclass(frozen=True)
class AccountGraph:
    accounts: tuple[str, ...]
    relations: Mapping[str, RelationEdges]

    @cached_property
    def index(self) -> dict[str, int]:
        return {account: position for position, account in enumerate(self.accounts)}

    @cached_property
    def pair_links(self) -> dict[tuple[int, int], dict[str, int]]:
        """Account pair -> {relation: number of shared tokens}, skipping hub tokens. Bounded by PAIR_LINK_CAP."""
        links: dict[tuple[int, int], dict[str, int]] = defaultdict(dict)
        for relation, edges in self.relations.items():
            for members in token_members(edges).values():
                if 2 <= len(members) <= PAIR_LINK_CAP[relation]:
                    for pair in combinations(members, 2):
                        links[pair][relation] = links[pair].get(relation, 0) + 1
        return dict(links)


def token_members(edges: RelationEdges) -> dict[int, list[int]]:
    """Token position -> sorted account positions, for tokens used by at least two accounts."""
    members: dict[int, list[int]] = defaultdict(list)
    shared = edges.degree[edges.token] > 1 if len(edges.token) else np.zeros(0, dtype=bool)
    for account, token in zip(edges.account[shared].tolist(), edges.token[shared].tolist(), strict=True):
        members[token].append(account)
    return {token: sorted(accounts) for token, accounts in members.items()}


def build_graph(events: Iterable[Mapping[str, Any]], exclude: frozenset[str] = frozenset()) -> AccountGraph:
    """Build the graph from sanitized events. `exclude` drops relations, which is how score attribution works."""
    incidences: dict[str, set[tuple[str, str]]] = {relation: set() for relation in RELATIONS}
    accounts: set[str] = set()
    for event in events:
        account = str(event["accountToken"])
        accounts.add(account)
        for relation in RELATIONS:
            token = event.get(f"{relation}Token")
            if token and relation not in exclude:
                incidences[relation].add((account, str(token)))
    ordered = tuple(sorted(accounts))
    position = {account: index for index, account in enumerate(ordered)}
    relations: dict[str, RelationEdges] = {}
    for relation, pairs in incidences.items():
        names = tuple(sorted({token for _, token in pairs}))
        token_position = {token: index for index, token in enumerate(names)}
        edges = sorted((position[account], token_position[token]) for account, token in pairs)
        account_index = np.array([account for account, _ in edges], dtype=np.int64)
        token_index = np.array([token for _, token in edges], dtype=np.int64)
        relations[relation] = RelationEdges(account_index, token_index, names, np.bincount(token_index, minlength=len(names)))
    return AccountGraph(ordered, relations)
