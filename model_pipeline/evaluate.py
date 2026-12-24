"""Evaluation helpers (offline only)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from model_pipeline.features import FloatArray

Labels = NDArray[np.int64]


def average_precision(labels: Labels, scores: FloatArray) -> float:
    """Area under precision-recall with tied scores handled as one threshold."""
    positives = int(labels.sum())
    if not positives:
        return float("nan")
    order = np.argsort(-scores, kind="stable")
    ranked, values = labels[order], scores[order]
    last_of_tie = np.append(np.diff(values) != 0, True)
    hits = np.cumsum(ranked)[last_of_tie]
    seen = np.arange(1, len(ranked) + 1)[last_of_tie]
    return float(np.sum(np.diff(np.append(0, hits)) / positives * hits / seen))


def precision_recall(labels: Labels, flagged: NDArray[np.bool_]) -> tuple[float, float]:
    hits = int((flagged & (labels == 1)).sum())
    return hits / max(int(flagged.sum()), 1), hits / max(int(labels.sum()), 1)


def threshold_for_precision(labels: Labels, scores: FloatArray, target: float) -> float:
    """Lowest threshold whose precision meets the target, which maximises recall under that constraint."""
    order = np.argsort(-scores, kind="stable")
    precision = np.cumsum(labels[order]) / np.arange(1, len(labels) + 1)
    values = scores[order]
    eligible = np.flatnonzero((precision >= target) & np.append(np.diff(values) != 0, True))
    return float(values[eligible[-1]]) if len(eligible) else float(values[0])


def expected_calibration_error(labels: Labels, scores: FloatArray, bins: int = 10) -> float:
    bucket = np.minimum((scores * bins).astype(int), bins - 1)
    return float(
        sum(abs(scores[bucket == b].mean() - labels[bucket == b].mean()) * (bucket == b).mean() for b in range(bins) if (bucket == b).any())
    )


def bootstrap_interval(worlds: Sequence[Any], statistic: Callable[[FloatArray], float], rounds: int = 400, seed: int = 0) -> list[float]:
    """95% interval that resamples whole worlds, because accounts inside a ring are not independent."""
    rng = np.random.default_rng(seed)
    members: dict[Any, list[int]] = defaultdict(list)
    for index, world in enumerate(worlds):
        members[world].append(index)
    groups = [np.array(value) for value in members.values()]
    draws = [statistic(np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])) for _ in range(rounds)]
    return [float(value) for value in np.nanpercentile(draws, [2.5, 97.5])]
