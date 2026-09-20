from __future__ import annotations

from pathlib import Path
from typing import Any

from model_pipeline.bundle import ModelBundle, load_bundle
from model_pipeline.features import build_features, normalize
from model_pipeline.model import graph_sage_rows
from model_pipeline.projection import Projection, project_accounts


class OnlineInference:
    """Load-only inference. This module deliberately imports no fitting entry point."""

    def __init__(self, bundle_path: Path) -> None:
        self.bundle: ModelBundle = load_bundle(bundle_path)

    def feature_tensor(self, events: list[dict[str, Any]]) -> tuple[Projection, list[str], list[list[float]]]:
        projection = project_accounts(events)
        features = build_features(projection)
        nodes = sorted(features)
        return projection, nodes, [features[node] for node in nodes]

    def predict(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        projection = project_accounts(events)
        features = build_features(projection)
        normalized = normalize(features, self.bundle.normalization)
        nodes = sorted(features)
        rows = graph_sage_rows(nodes, normalized, [(edge.source, edge.target) for edge in projection.edges])
        threshold = float(self.bundle.thresholds["review"])
        return [
            {"accountToken": node, "score": self.bundle.model.predict(row), "review": self.bundle.model.predict(row) >= threshold}
            for node, row in zip(nodes, rows, strict=True)
        ]
