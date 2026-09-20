from __future__ import annotations

import json
from pathlib import Path

import pytest

from model_pipeline.bundle import REQUIRED_FILES, load_bundle
from model_pipeline.features import build_features
from model_pipeline.model import LogisticModel, graph_sage_rows
from model_pipeline.online import OnlineInference
from model_pipeline.projection import project_accounts
from model_pipeline.split import assert_isolated, events_for_components, split_components
from model_pipeline.synthetic import generate_dataset
from model_pipeline.train import prepare_split, sanitize

BUNDLE = Path(__file__).parents[1] / "artifacts" / "v1"


def test_synthetic_generator_is_deterministic_and_reserved() -> None:
    first = generate_dataset()
    second = generate_dataset()
    assert first == second
    assert {"normal", "cycle", "fan_out", "dense_collusion", "shared_device"} == set(first["componentPatterns"].values())
    assert all(event["email"].endswith(".example") for event in first["events"])
    assert all(event["ip"].startswith(("192.0.2.", "198.51.100.", "203.0.113.")) for event in first["events"])


def test_held_out_component_edges_and_labels_are_isolated() -> None:
    dataset = generate_dataset()
    splits = split_components(dataset)
    assert_isolated(dataset, splits)
    accounts = {
        name: {event["accountAlias"] for event in events_for_components(dataset["events"], components)}
        for name, components in splits.items()
    }
    assert not accounts["train"] & accounts["validation"]
    assert not accounts["train"] & accounts["test"]
    for components in splits.values():
        projection, _, labels = prepare_split(dataset, components)
        assert set(projection.nodes) == set(labels)
        assert all(edge.source in labels and edge.target in labels for edge in projection.edges)


def test_offline_online_feature_builder_parity() -> None:
    dataset = generate_dataset()
    raw = events_for_components(dataset["events"], split_components(dataset)["test"])
    events, _ = sanitize(raw)
    offline_projection = project_accounts(events)
    offline = build_features(offline_projection)
    online = OnlineInference(BUNDLE)
    projection, nodes, tensor = online.feature_tensor(events)
    assert projection == offline_projection
    assert tensor == [offline[node] for node in nodes]


def test_bundle_is_complete_and_provenance_is_safe() -> None:
    assert all((BUNDLE / name).is_file() for name in REQUIRED_FILES)
    bundle = load_bundle(BUNDLE)
    assert bundle.normalization["fittedOn"] == "train"
    assert bundle.thresholds["selectedOn"] == "validation"
    assert bundle.card["syntheticOnly"] is True


def test_online_inference_never_trains(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("training was called online")

    monkeypatch.setattr(LogisticModel, "fit", forbidden)
    dataset = generate_dataset()
    events, _ = sanitize(events_for_components(dataset["events"], split_components(dataset)["test"]))
    predictions = OnlineInference(BUNDLE).predict(events)
    assert predictions


def test_graph_sage_equivalent_concatenates_mean_neighbor_features() -> None:
    nodes = ["a", "b", "c"]
    normalized = {"a": [1.0, 2.0], "b": [3.0, 4.0], "c": [5.0, 8.0]}
    rows = graph_sage_rows(nodes, normalized, [("a", "b"), ("a", "c")])
    assert rows == [
        [1.0, 2.0, 4.0, 6.0],
        [3.0, 4.0, 1.0, 2.0],
        [5.0, 8.0, 1.0, 2.0],
    ]


def test_schema_and_model_card_are_versioned_json() -> None:
    schema = json.loads((BUNDLE / "feature_schema.json").read_text())
    assert schema["schemaVersion"] == "1.0.0"
    assert [feature["name"] for feature in schema["features"]][0] == "degree"
