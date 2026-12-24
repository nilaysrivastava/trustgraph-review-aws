"""Versioned, integrity-checked model bundle. Loading never executes code (no pickle)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from model_pipeline.features import FEATURES, FloatArray
from model_pipeline.graph import RELATIONS

ARTIFACTS = Path(__file__).parent / "artifacts" / "v2"
WEIGHTS_FILE = "weights.npz"
METADATA_FILE = "metadata.json"
CHECKSUM_FILE = "SHA256SUMS"


class BundleError(ValueError):
    pass


@dataclass(frozen=True)
class ModelBundle:
    weights: Mapping[str, FloatArray]
    metadata: Mapping[str, Any]

    @property
    def model_version(self) -> str:
        return str(self.metadata["modelVersion"])

    @property
    def threshold(self) -> float:
        return float(self.metadata["threshold"]["value"])


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_bundle(path: Path, weights: Mapping[str, FloatArray], metadata: Mapping[str, Any]) -> None:
    path.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, Any] = {name: np.asarray(value, dtype=np.float64) for name, value in weights.items()}
    np.savez(path / WEIGHTS_FILE, **arrays)
    (path / METADATA_FILE).write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [f"{_digest(path / name)}  {name}" for name in (WEIGHTS_FILE, METADATA_FILE)]
    (path / CHECKSUM_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_bundle(path: Path = ARTIFACTS) -> ModelBundle:
    missing = [name for name in (WEIGHTS_FILE, METADATA_FILE, CHECKSUM_FILE) if not (path / name).is_file()]
    if missing:
        raise BundleError(f"Incomplete model bundle: {', '.join(missing)}")
    for line in (path / CHECKSUM_FILE).read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        if _digest(path / name) != expected:
            raise BundleError(f"Checksum mismatch for {name}")
    metadata = json.loads((path / METADATA_FILE).read_text(encoding="utf-8"))
    if tuple(metadata["features"]) != FEATURES or tuple(metadata["relations"]) != RELATIONS:
        raise BundleError("Bundle was trained with a different feature or relation contract")
    if metadata["normalization"]["fittedOn"] != "train" or metadata["threshold"]["selectedOn"] != "validation":
        raise BundleError("Normalization must come from train and the threshold from validation")
    with np.load(path / WEIGHTS_FILE, allow_pickle=False) as archive:
        weights = {name: archive[name] for name in archive.files}
    return ModelBundle(weights, metadata)
