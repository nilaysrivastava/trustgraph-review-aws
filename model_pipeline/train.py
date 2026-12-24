"""Offline training and evaluation. Requires model_pipeline/requirements-train.txt; never imported by serving code.

python -m model_pipeline.train              # retrain, evaluate, write artifacts/v2
python -m model_pipeline.train --holdouts   # also measure fraud types the model never saw in training
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.mixture import GaussianMixture

from model_pipeline import MODEL_VERSION, SEED
from model_pipeline.analysis import reviewable_rings
from model_pipeline.bundle import ARTIFACTS, ModelBundle, load_bundle, save_bundle
from model_pipeline.evaluate import (
    average_precision,
    bootstrap_interval,
    expected_calibration_error,
    precision_recall,
    threshold_for_precision,
)
from model_pipeline.features import FEATURES, GRAPH_FEATURES, OWN_FEATURES, FloatArray, build_features
from model_pipeline.graph import RELATIONS, STRONG_RELATIONS, AccountGraph, build_graph
from model_pipeline.serving import RiskModel, novelty, relation_messages, sigmoid
from model_pipeline.synthetic import FRAUD_SCENARIOS, as_sanitized, generate_world

HIDDEN = 24
TARGET_PRECISION = 0.80
NOVELTY_FALSE_ALARM_RATE = 0.005
SPLITS = {"train": range(10_000, 10_160), "validation": range(20_000, 20_050), "test": range(30_000, 30_080)}
CO_USERS = [FEATURES.index(f"log_co_users_{relation}") for relation in RELATIONS]


@dataclass
class Split:
    rows: FloatArray
    labels: np.ndarray[Any, Any]
    world: list[int]
    scenario: np.ndarray[Any, Any]
    group: list[str]
    graphs: list[AccountGraph]

    @property
    def offsets(self) -> list[int]:
        return np.cumsum([0, *(len(graph.accounts) for graph in self.graphs)]).tolist()


def load_split(seeds: range, fraud: tuple[str, ...] = FRAUD_SCENARIOS) -> Split:
    rows: list[FloatArray] = []
    graphs: list[AccountGraph] = []
    labels: list[int] = []
    worlds: list[int] = []
    scenario: list[str] = []
    group: list[str] = []
    for seed in seeds:
        world = generate_world(seed, fraud_scenarios=fraud)
        events = as_sanitized(world.events)
        graph = build_graph(events)
        rows.append(build_features(events, graph))
        graphs.append(graph)
        labels.extend(world.labels[account] for account in graph.accounts)
        scenario.extend(world.scenario[account] for account in graph.accounts)
        group.extend(world.group[account] for account in graph.accounts)
        worlds.extend([seed] * len(graph.accounts))
    return Split(np.vstack(rows), np.array(labels), worlds, np.array(scenario), group, graphs)


def neighbour_rows(split: Split, rows: FloatArray) -> FloatArray:
    """Hand-made graph aggregation, so the boosted-tree baseline sees the same one-hop information as the GNN."""
    blocks = []
    for graph, start in zip(split.graphs, split.offsets, strict=False):
        own = rows[start : start + len(graph.accounts)]
        blocks.append(np.hstack([own, *(relation_messages(own, graph.relations[relation]) for relation in RELATIONS)]))
    return np.vstack(blocks)


class TorchSage(torch.nn.Module):
    """Same equations as serving.forward; the parity test compares the two."""

    def __init__(self, width: int) -> None:
        super().__init__()
        self.self1, self.self2 = torch.nn.Linear(width, HIDDEN), torch.nn.Linear(HIDDEN, HIDDEN)
        self.relations1 = torch.nn.ModuleDict({relation: torch.nn.Linear(width, HIDDEN, bias=False) for relation in RELATIONS})
        self.relations2 = torch.nn.ModuleDict({relation: torch.nn.Linear(HIDDEN, HIDDEN, bias=False) for relation in RELATIONS})
        self.readout = torch.nn.Linear(width + 2 * HIDDEN, 1)

    def forward(self, rows: torch.Tensor, adjacency: dict[str, Any]) -> torch.Tensor:
        hidden, layers = rows, [rows]
        for own, relations in ((self.self1, self.relations1), (self.self2, self.relations2)):
            total = own(hidden)
            for relation, projection in relations.items():
                total = total + projection(torch_messages(hidden, adjacency[relation]))
            hidden = torch.nn.functional.dropout(torch.relu(total), 0.2, self.training)
            layers.append(hidden)
        return self.readout(torch.cat(layers, dim=1)).squeeze(1)

    def export(self) -> dict[str, FloatArray]:
        def array(value: Any) -> FloatArray:
            return value.detach().double().numpy()

        weights = {"readout": array(self.readout.weight)[0], "readout_bias": array(self.readout.bias)}
        for layer, own, relations in ((1, self.self1, self.relations1), (2, self.self2, self.relations2)):
            weights |= {f"self{layer}": array(own.weight), f"bias{layer}": array(own.bias)}
            weights |= {f"{relation}{layer}": array(module.weight) for relation, module in relations.items()}
        return weights


def torch_adjacency(split: Split) -> dict[str, Any]:
    """Block-diagonal batch: every world is one disconnected component of a single large graph."""
    result = {}
    for relation in RELATIONS:
        accounts: list[Any] = []
        tokens: list[Any] = []
        degrees: list[Any] = []
        token_offset = 0
        for graph, start in zip(split.graphs, split.offsets, strict=False):
            edges = graph.relations[relation]
            degree = edges.degree[edges.token]
            keep = degree > 1
            accounts.append(edges.account[keep] + start)
            tokens.append(edges.token[keep] + token_offset)
            degrees.append(degree[keep])
            token_offset += len(edges.token_names)
        account_index, users = torch.tensor(np.concatenate(accounts)), torch.tensor(np.concatenate(degrees), dtype=torch.float32)
        counts = torch.bincount(account_index, minlength=len(split.labels)).clamp(min=1)
        result[relation] = (account_index, torch.tensor(np.concatenate(tokens)), users, counts, token_offset)
    return result


def torch_messages(hidden: torch.Tensor, adjacency: Any) -> torch.Tensor:
    account, token, degree, counts, tokens = adjacency
    totals = hidden.new_zeros(tokens, hidden.shape[1]).index_add(0, token, hidden[account])
    messages = (totals[token] - hidden[account]) / (degree - 1)[:, None] / torch.log2(1 + degree)[:, None]
    return hidden.new_zeros(hidden.shape).index_add(0, account, messages) / counts[:, None]


def fit_sage(train: Split, rows: FloatArray, validation: Split, validation_rows: FloatArray, seed: int) -> tuple[TorchSage, FloatArray]:
    torch.manual_seed(seed)
    model = TorchSage(rows.shape[1])
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.01, weight_decay=0.01)
    x, y, edges = torch.tensor(rows, dtype=torch.float32), torch.tensor(train.labels, dtype=torch.float32), torch_adjacency(train)
    vx, v_edges = torch.tensor(validation_rows, dtype=torch.float32), torch_adjacency(validation)
    best, best_state, patience = -1.0, model.state_dict(), 0
    for epoch in range(300):
        model.train()
        optimizer.zero_grad()
        torch.nn.functional.binary_cross_entropy_with_logits(model(x, edges), y).backward()  # type: ignore[no-untyped-call]
        optimizer.step()
        if epoch % 5 == 4:
            model.eval()
            with torch.no_grad():
                score = average_precision(validation.labels, model(vx, v_edges).double().numpy())
            if score > best:
                best, patience, best_state = score, 0, {key: value.clone() for key, value in model.state_dict().items()}
            else:
                patience += 1
            if patience >= 10:
                break
    model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        return model, model(vx, v_edges).double().numpy()


def predict_sage(model: TorchSage, split: Split, rows: FloatArray) -> FloatArray:
    with torch.no_grad():
        logits: FloatArray = model(torch.tensor(rows, dtype=torch.float32), torch_adjacency(split)).double().numpy()
    return logits


def ring_recall(split: Split, flagged: np.ndarray[Any, Any]) -> float:
    """A ring counts as found when at least half of its members are flagged."""
    rings: dict[str, list[bool]] = {}
    for label, scenario, group, hit in zip(split.labels, split.scenario, split.group, flagged, strict=True):
        if label and scenario != "lone_actor":
            rings.setdefault(group, []).append(bool(hit))
    return float(np.mean([np.mean(hits) >= 0.5 for hits in rings.values()]))


def report(split: Split, scores: FloatArray, threshold: float) -> dict[str, Any]:
    flagged = scores >= threshold
    precision, recall = precision_recall(split.labels, flagged)
    return {
        "prAuc": average_precision(split.labels, scores),
        "prAuc95": bootstrap_interval(split.world, lambda index: average_precision(split.labels[index], scores[index])),
        "precision": precision,
        "recall": recall,
        "ringRecall": ring_recall(split, flagged),
        "flagRateByScenario": {str(name): float(flagged[split.scenario == name].mean()) for name in np.unique(split.scenario)},
    }


def fit_novelty(rows: FloatArray, labels: np.ndarray[Any, Any]) -> dict[str, FloatArray]:
    """Density of *legitimate* sharing. It never sees a fraud label, so it can react to fraud nobody has labelled yet."""
    columns = [FEATURES.index(name) for name in GRAPH_FEATURES]
    mixture = GaussianMixture(8, reg_covar=1e-2, random_state=SEED).fit(rows[labels == 0][:, columns])
    return {
        "mixture_log_weights": np.log(mixture.weights_),
        "mixture_means": mixture.means_,
        "mixture_precision_cholesky": mixture.precisions_cholesky_,
    }


def novelty_threshold(mixture: dict[str, FloatArray], rows: FloatArray, labels: np.ndarray[Any, Any]) -> float:
    return float(np.quantile(novelty(mixture, rows)[labels == 0], 1 - NOVELTY_FALSE_ALARM_RATE))


def fit_all(train: Split, validation: Split, seeds: int) -> tuple[dict[str, Any], dict[str, Any], TorchSage]:
    """Return scoring functions for every candidate plus the statistics and torch model needed for export."""
    mean, std = train.rows.mean(axis=0), train.rows.std(axis=0)
    std[std == 0] = 1.0

    def z(split: Split) -> FloatArray:
        return (split.rows - mean) / std

    own = [FEATURES.index(name) for name in OWN_FEATURES]
    strong = CO_USERS[: len(STRONG_RELATIONS)]
    own_trees = HistGradientBoostingClassifier(random_state=SEED, early_stopping=False, max_iter=150, learning_rate=0.05)
    own_trees.fit(train.rows[:, own], train.labels)
    linear = LogisticRegression(max_iter=2000).fit(z(train), train.labels)
    trees = HistGradientBoostingClassifier(random_state=SEED, early_stopping=False, max_iter=150, learning_rate=0.05)
    trees.fit(neighbour_rows(train, z(train)), train.labels)
    sages = [fit_sage(train, z(train), validation, z(validation), SEED + offset) for offset in range(seeds)]
    ranked = sorted(sages, key=lambda item: average_precision(validation.labels, item[1]), reverse=True)
    best = ranked[0][0]
    candidates: dict[str, Any] = {
        "rule_shared_strong_identifier": lambda split: np.expm1(split.rows[:, strong]).max(axis=1),
        "trees_own_activity_only": lambda split: own_trees.predict_proba(split.rows[:, own])[:, 1],
        "logistic_graph_features": lambda split: linear.predict_proba(z(split))[:, 1],
        "trees_graph_and_neighbour_features": lambda split: trees.predict_proba(neighbour_rows(split, z(split)))[:, 1],
        "relational_sage": lambda split: predict_sage(best, split, z(split)),
    }
    extra = {"mean": mean, "std": std, "seedModels": [model for model, _ in sages], "z": z, "mixture": fit_novelty(z(train), train.labels)}
    return candidates, extra, best


def export_bundle(candidates: dict[str, Any], extra: dict[str, Any], best: TorchSage, validation: Split) -> ModelBundle:
    """Calibrate and pick both thresholds on validation, then package exactly what serving loads."""
    # Platt scaling turns logits into probabilities an analyst can read at face value.
    logits = candidates["relational_sage"](validation)
    platt = LogisticRegression(C=1e6).fit(logits[:, None], validation.labels)
    slope, intercept = float(platt.coef_[0, 0]), float(platt.intercept_[0])
    calibrated = sigmoid(slope * logits + intercept)
    metadata = {
        "modelVersion": MODEL_VERSION,
        "architecture": f"2-layer relational GraphSAGE, {HIDDEN} hidden units, hub-damped mean aggregation, jumping-knowledge readout",
        "syntheticOnly": True,
        "seed": SEED,
        "features": list(FEATURES),
        "relations": list(RELATIONS),
        "normalization": {"fittedOn": "train", "mean": extra["mean"].tolist(), "std": extra["std"].tolist()},
        "calibration": {"fittedOn": "validation", "slope": slope, "intercept": intercept},
        "threshold": {
            "selectedOn": "validation",
            "policy": f"highest recall with precision >= {TARGET_PRECISION}",
            "value": threshold_for_precision(validation.labels, calibrated, TARGET_PRECISION),
        },
        "novelty": {
            "fittedOn": "legitimate training accounts",
            "threshold": novelty_threshold(extra["mixture"], extra["z"](validation), validation.labels),
            "policy": f"{NOVELTY_FALSE_ALARM_RATE:.1%} false alarms on legitimate validation accounts",
        },
        "referenceScores": (np.histogram(calibrated, np.linspace(0, 1, 11))[0] / len(calibrated)).tolist(),
        "trainedWith": {"python": sys.version.split()[0], "torch": torch.__version__, "numpy": np.__version__},
    }
    return ModelBundle(best.export() | extra["mixture"], metadata)


@dataclass
class Served:
    """Decisions of the shipped code path on whole worlds, not a re-implementation of it."""

    scores: FloatArray
    known: np.ndarray[Any, Any]
    novel: np.ndarray[Any, Any]
    in_case: np.ndarray[Any, Any]


def serve(bundle: ModelBundle, seeds: range) -> Served:
    model, parts = RiskModel(bundle), []
    for seed in seeds:
        scored = model.score(as_sanitized(generate_world(seed).events))
        in_case = np.zeros(len(scored.scores), dtype=bool)
        in_case[[member for ring in reviewable_rings(scored) for member in ring]] = True
        parts.append((scored.scores, scored.known, scored.novel, in_case))
    return Served(*(np.concatenate(column) for column in zip(*parts, strict=True)))


def holdout_result(hidden: str) -> dict[str, float]:
    """Remove one fraud type from training and validation, then measure recall on that type in the untouched test set."""
    torch.set_num_threads(2)
    remaining = tuple(name for name in FRAUD_SCENARIOS if name != hidden)
    train, tune, test = load_split(SPLITS["train"], remaining), load_split(SPLITS["validation"], remaining), load_split(SPLITS["test"])
    candidates, extra, best = fit_all(train, tune, seeds=1)
    trees = candidates["trees_graph_and_neighbour_features"]
    served = serve(export_bundle(candidates, extra, best, tune), SPLITS["test"])
    target = test.scenario == hidden
    return {
        "boosted_trees": float((trees(test) >= threshold_for_precision(tune.labels, trees(tune), TARGET_PRECISION))[target].mean()),
        "relational_sage": float(served.known[target].mean()),
        "sage_plus_novelty_as_served": float(served.in_case[target].mean()),
    }


def holdout_results() -> dict[str, Any]:
    hidden = [name for name in FRAUD_SCENARIOS if name != "lone_actor"]
    with ProcessPoolExecutor(max_workers=2) as pool:
        return dict(zip(hidden, pool.map(holdout_result, hidden), strict=True))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=ARTIFACTS)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--holdouts", action="store_true")
    args = parser.parse_args()
    started = time.time()
    splits = {name: load_split(seeds) for name, seeds in SPLITS.items()}
    train, validation, test = splits["train"], splits["validation"], splits["test"]
    candidates, extra, best = fit_all(train, validation, args.seeds)

    results = {}
    for name, predict in candidates.items():
        validation_scores = predict(validation)
        threshold = threshold_for_precision(validation.labels, validation_scores, TARGET_PRECISION)
        results[name] = {
            "validationPrAuc": average_precision(validation.labels, validation_scores),
            **report(test, predict(test), threshold),
        }
    seed_scores = [average_precision(test.labels, predict_sage(model, test, extra["z"](test))) for model in extra["seedModels"]]

    tree_scores, sage_scores = (candidates[name](test) for name in ("trees_graph_and_neighbour_features", "relational_sage"))
    paired = bootstrap_interval(
        test.world,
        lambda index: average_precision(test.labels[index], sage_scores[index]) - average_precision(test.labels[index], tree_scores[index]),
    )

    bundle = export_bundle(candidates, extra, best, validation)
    served = serve(bundle, SPLITS["test"])
    lanes = {}
    for name, mask in {"known_pattern": served.known, "novel_structure": served.novel, "cases_as_served": served.in_case}.items():
        precision, recall = precision_recall(test.labels, mask)
        false_alarms = float(mask[test.labels == 0].mean())
        lanes[name] = {"precision": precision, "recall": recall, "ringRecall": ring_recall(test, mask), "falseAlarmRate": false_alarms}
    metadata = {
        **bundle.metadata,
        "splits": {
            name: {"worlds": len(split.graphs), "accounts": len(split.labels), "fraudRate": float(split.labels.mean())}
            for name, split in splits.items()
        },
        "results": results,
        "lanes": lanes,
        "seedPrAuc": seed_scores,
        "sageMinusTreesPrAuc95": paired,
        "calibrationErrorOnTest": expected_calibration_error(test.labels, served.scores),
        "unseenFraudRecall": holdout_results() if args.holdouts else None,
    }
    save_bundle(args.output, bundle.weights, metadata)
    load_bundle(args.output)
    shown = ("splits", "results", "lanes", "seedPrAuc", "sageMinusTreesPrAuc95", "calibrationErrorOnTest", "unseenFraudRecall")
    print(json.dumps({key: metadata[key] for key in shown}, indent=1))
    print(f"finished in {time.time() - started:.0f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
