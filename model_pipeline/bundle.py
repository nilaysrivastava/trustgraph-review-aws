from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from model_pipeline.model import LogisticModel

REQUIRED_FILES = (
    "model_state.pt",
    "feature_schema.json",
    "normalization.json",
    "thresholds.json",
    "model_card.json",
)


@dataclass(frozen=True)
class ModelBundle:
    model: LogisticModel
    state: dict[str, Any]
    schema: dict[str, Any]
    normalization: dict[str, Any]
    thresholds: dict[str, Any]
    card: dict[str, Any]


def load_bundle(path: Path) -> ModelBundle:
    missing = [name for name in REQUIRED_FILES if not (path / name).is_file()]
    if missing:
        raise ValueError(f"Incomplete model bundle: {', '.join(missing)}")
    loaded = {name: json.loads((path / name).read_text(encoding="utf-8")) for name in REQUIRED_FILES}
    state = loaded["model_state.pt"]
    if loaded["normalization.json"].get("fittedOn") != "train":
        raise ValueError("Normalization provenance is not train-only")
    if loaded["thresholds.json"].get("selectedOn") != "validation":
        raise ValueError("Threshold provenance is not validation-only")
    return ModelBundle(
        model=LogisticModel(list(state["weights"]), float(state["bias"])),
        state=state,
        schema=loaded["feature_schema.json"],
        normalization=loaded["normalization.json"],
        thresholds=loaded["thresholds.json"],
        card=loaded["model_card.json"],
    )
