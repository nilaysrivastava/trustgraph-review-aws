"""Load-only inference in numpy. Training needs torch; serving must not, so the Lambda image stays small."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import numpy as np
from numpy.typing import NDArray

from model_pipeline.bundle import ModelBundle, load_bundle
from model_pipeline.features import FEATURES, GRAPH_FEATURES, FloatArray, build_features
from model_pipeline.graph import RELATIONS, AccountGraph, RelationEdges, build_graph

NDArrayBool = NDArray[np.bool_]


def relation_messages(hidden: FloatArray, edges: RelationEdges) -> FloatArray:
    """Mean over an account's shared tokens of the mean hidden state of its co-users, damped for hub tokens.

    The account itself is excluded, and a token with k users is weighted 1/log2(1 + k), so a carrier IP used by
    hundreds of strangers says far less than a card used by three accounts.
    """
    output = np.zeros_like(hidden)
    if not len(edges.account):
        return output
    degree = edges.degree[edges.token]
    keep = degree > 1
    account, token, degree = edges.account[keep], edges.token[keep], degree[keep].astype(np.float64)
    if not len(account):
        return output
    totals = np.zeros((len(edges.token_names), hidden.shape[1]))
    np.add.at(totals, token, hidden[account])
    messages = (totals[token] - hidden[account]) / (degree - 1)[:, None] / np.log2(1 + degree)[:, None]
    np.add.at(output, account, messages)
    counts = np.bincount(account, minlength=len(hidden))
    return output / np.maximum(counts, 1)[:, None]


def forward(weights: Mapping[str, FloatArray], rows: FloatArray, graph: AccountGraph) -> FloatArray:
    """Two relational GraphSAGE layers with a jumping-knowledge readout. Returns logits."""
    hidden = rows
    layers = []
    for layer in (1, 2):
        total = hidden @ weights[f"self{layer}"].T + weights[f"bias{layer}"]
        for relation in RELATIONS:
            total = total + relation_messages(hidden, graph.relations[relation]) @ weights[f"{relation}{layer}"].T
        hidden = np.maximum(total, 0.0)
        layers.append(hidden)
    logits: FloatArray = np.concatenate([rows, *layers], axis=1) @ weights["readout"] + weights["readout_bias"]
    return logits


def novelty(weights: Mapping[str, FloatArray], rows: FloatArray) -> FloatArray:
    """Negative log-likelihood under a Gaussian mixture of legitimate sharing. High means "nothing honest looks like this"."""
    structure = rows[:, [FEATURES.index(name) for name in GRAPH_FEATURES]]
    components = []
    for log_weight, mean, cholesky in zip(
        weights["mixture_log_weights"], weights["mixture_means"], weights["mixture_precision_cholesky"], strict=True
    ):
        distance = (((structure - mean) @ cholesky) ** 2).sum(axis=1)
        constant = np.log(np.diag(cholesky)).sum() - 0.5 * structure.shape[1] * np.log(2 * np.pi)
        components.append(log_weight + constant - 0.5 * distance)
    result: FloatArray = -np.logaddexp.reduce(np.array(components), axis=0)
    return result


def sigmoid(values: FloatArray) -> FloatArray:
    result: FloatArray = 1.0 / (1.0 + np.exp(-np.clip(values, -60, 60)))
    return result


@dataclass(frozen=True)
class Scored:
    graph: AccountGraph
    scores: FloatArray  # calibrated probability from the supervised model
    known: NDArrayBool  # crossed the supervised threshold
    novel: NDArrayBool  # sharing structure is implausible for legitimate accounts
    features: FloatArray
    embeddings: FloatArray  # standardised, clipped features; used for precedent search

    @property
    def flagged(self) -> NDArrayBool:
        return self.known | self.novel


class RiskModel:
    def __init__(self, bundle: ModelBundle | None = None) -> None:
        self.bundle = bundle or load_bundle()

    @cached_property
    def _statistics(self) -> tuple[FloatArray, FloatArray]:
        statistics = self.bundle.metadata["normalization"]
        return np.array(statistics["mean"]), np.array(statistics["std"])

    def _rows(self, events: Sequence[Mapping[str, Any]], graph: AccountGraph, exclude: frozenset[str] = frozenset()) -> FloatArray:
        mean, std = self._statistics
        rows: FloatArray = (build_features(events, graph, exclude) - mean) / std
        return rows

    def _calibrated(self, rows: FloatArray, graph: AccountGraph) -> FloatArray:
        calibration = self.bundle.metadata["calibration"]
        return sigmoid(calibration["slope"] * forward(self.bundle.weights, rows, graph) + calibration["intercept"])

    def score(self, events: Sequence[Mapping[str, Any]]) -> Scored:
        graph = build_graph(events)
        mean, std = self._statistics
        rows = self._rows(events, graph)
        scores = self._calibrated(rows, graph)
        alarm = novelty(self.bundle.weights, rows) >= self.bundle.metadata["novelty"]["threshold"]
        return Scored(graph, scores, scores >= self.bundle.threshold, alarm, rows * std + mean, np.clip(rows, -4, 4))

    def without_relation(self, events: Sequence[Mapping[str, Any]], relation: str) -> FloatArray:
        """Counterfactual scores with one identifier type hidden. `score - without` is that type's contribution."""
        exclude = frozenset({relation})
        graph = build_graph(events, exclude)
        return self._calibrated(self._rows(events, graph, exclude), graph)
