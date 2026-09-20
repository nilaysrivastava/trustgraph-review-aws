from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import random
from pathlib import Path
from typing import Any

from model_pipeline import MODEL_VERSION, SEED
from model_pipeline.features import SCHEMA_PATH, build_features, feature_names, normalize
from model_pipeline.model import LogisticModel, graph_sage_rows
from model_pipeline.projection import Projection, project_accounts
from model_pipeline.split import assert_isolated, events_for_components, split_components
from model_pipeline.synthetic import generate_dataset

DEMO_TOKEN_KEY = b"trustgraph-synthetic-offline-key-v1"


def token(value: str) -> str:
    return hmac.new(DEMO_TOKEN_KEY, value.strip().lower().encode(), hashlib.sha256).hexdigest()


def sanitize(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    sanitized: list[dict[str, Any]] = []
    aliases: dict[str, str] = {}
    for event in events:
        account_token = token(str(event["accountAlias"]))
        aliases[account_token] = str(event["accountAlias"])
        sanitized.append(
            {
                "eventId": event["eventId"],
                "componentId": event["componentId"],
                "occurredAt": event["occurredAt"],
                "accountToken": account_token,
                "amountPaise": event["amountPaise"],
                "currency": event["currency"],
                "deviceToken": token(str(event["deviceId"])),
                "cardToken": token(str(event["cardFingerprint"])),
                "ipToken": token(str(event["ip"])),
                "beneficiaryToken": token(str(event["beneficiaryAlias"])),
            }
        )
    return sanitized, aliases


def fit_normalization(rows: list[list[float]]) -> dict[str, Any]:
    width = len(rows[0])
    means = [sum(row[i] for row in rows) / len(rows) for i in range(width)]
    standard_deviations = []
    for i, mean in enumerate(means):
        variance = sum((row[i] - mean) ** 2 for row in rows) / len(rows)
        standard_deviations.append(math.sqrt(variance) or 1.0)
    return {"fittedOn": "train", "mean": means, "standardDeviation": standard_deviations}


def metrics(labels: list[int], scores: list[float], threshold: float) -> dict[str, float]:
    predictions = [int(score >= threshold) for score in scores]
    tp = sum(p == 1 and y == 1 for p, y in zip(predictions, labels, strict=True))
    fp = sum(p == 1 and y == 0 for p, y in zip(predictions, labels, strict=True))
    fn = sum(p == 0 and y == 1 for p, y in zip(predictions, labels, strict=True))
    tn = sum(p == 0 and y == 0 for p, y in zip(predictions, labels, strict=True))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"accuracy": (tp + tn) / len(labels), "precision": precision, "recall": recall, "f1": f1}


def choose_threshold(labels: list[int], scores: list[float]) -> float:
    candidates = sorted({0.5, *scores})
    return max(candidates, key=lambda value: (metrics(labels, scores, value)["f1"], -abs(value - 0.5)))


def prepare_split(dataset: dict[str, Any], components: set[str]) -> tuple[Projection, dict[str, list[float]], dict[str, int]]:
    source = events_for_components(dataset["events"], components)
    sanitized, aliases = sanitize(source)
    projection = project_accounts(sanitized)
    rows = build_features(projection)
    labels = {node: int(dataset["labels"][alias]) for node, alias in aliases.items()}
    return projection, rows, labels


def train_once(output: Path) -> dict[str, Any]:
    random.seed(SEED)
    dataset = generate_dataset()
    splits = split_components(dataset)
    assert_isolated(dataset, splits)
    prepared = {name: prepare_split(dataset, components) for name, components in splits.items()}
    train_projection, train_features, train_labels = prepared["train"]
    statistics = fit_normalization(list(train_features.values()))
    normalized = {name: normalize(features, statistics) for name, (_projection, features, _labels) in prepared.items()}

    train_nodes = sorted(train_features)
    train_y = [train_labels[node] for node in train_nodes]
    baseline = LogisticModel.fit([normalized["train"][node] for node in train_nodes], train_y)
    train_edges = [(edge.source, edge.target) for edge in train_projection.edges]
    structural = LogisticModel.fit(graph_sage_rows(train_nodes, normalized["train"], train_edges), train_y)

    validation_projection, validation_features, validation_labels = prepared["validation"]
    validation_nodes = sorted(validation_features)
    validation_rows = graph_sage_rows(
        validation_nodes,
        normalized["validation"],
        [(edge.source, edge.target) for edge in validation_projection.edges],
    )
    threshold = choose_threshold(
        [validation_labels[node] for node in validation_nodes],
        [structural.predict(row) for row in validation_rows],
    )

    results: dict[str, Any] = {}
    for split_name in ("validation", "test"):
        projection, features, labels = prepared[split_name]
        nodes = sorted(features)
        y = [labels[node] for node in nodes]
        baseline_scores = [baseline.predict(normalized[split_name][node]) for node in nodes]
        structural_rows = graph_sage_rows(nodes, normalized[split_name], [(edge.source, edge.target) for edge in projection.edges])
        structural_scores = [structural.predict(row) for row in structural_rows]
        results[split_name] = {
            "accounts": len(nodes),
            "components": len(splits[split_name]),
            "baseline": metrics(y, baseline_scores, threshold),
            "structural": metrics(y, structural_scores, threshold),
        }

    output.mkdir(parents=True, exist_ok=True)
    state = {
        "bundleVersion": "1.0.0",
        "modelVersion": MODEL_VERSION,
        "architecture": "mean-neighbor GraphSAGE-equivalent logistic classifier",
        "weights": structural.weights,
        "bias": structural.bias,
    }
    (output / "model_state.pt").write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "feature_schema.json").write_text(SCHEMA_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    (output / "normalization.json").write_text(json.dumps(statistics, indent=2) + "\n", encoding="utf-8")
    (output / "thresholds.json").write_text(
        json.dumps({"selectedOn": "validation", "review": threshold}, indent=2) + "\n", encoding="utf-8"
    )
    card = {
        "modelVersion": MODEL_VERSION,
        "syntheticOnly": True,
        "seed": SEED,
        "splitPolicy": "complete component replicas: 0-1 train, 2 validation, 3 test",
        "normalizationFit": "train only",
        "thresholdSelection": "validation only",
        "featureCount": len(feature_names()),
        "results": results,
        "limitations": [
            "Evaluated only on deterministic synthetic structures.",
            "No calibration or validity claim transfers to real payment activity.",
            "A small linear readout limits representation capacity.",
        ],
    }
    (output / "model_card.json").write_text(json.dumps(card, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return card


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("model_pipeline/artifacts/v1"))
    args = parser.parse_args()
    print(json.dumps(train_once(args.output), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
