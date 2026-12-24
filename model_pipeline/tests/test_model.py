from __future__ import annotations

import shutil
import subprocess
import sys
import time
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from model_pipeline.analysis import analyze, population_stability_index, reviewable_rings
from model_pipeline.bundle import ARTIFACTS, BundleError, load_bundle
from model_pipeline.evaluate import average_precision, precision_recall, threshold_for_precision
from model_pipeline.features import FEATURES, build_features
from model_pipeline.graph import PAIR_LINK_CAP, build_graph
from model_pipeline.serving import RiskModel, relation_messages
from model_pipeline.synthetic import FRAUD_SCENARIOS, as_sanitized, generate_world

MODEL = RiskModel()


def event(number: int, account: str, minute: int = 0, **tokens: str) -> dict[str, Any]:
    base = {"eventId": f"e{number}", "accountToken": account, "amountPaise": 50_000, "occurredAt": f"2026-01-01T10:{minute:02d}:00+00:00"}
    return {**base, **{f"{relation}Token": value for relation, value in tokens.items()}}


# Data --------------------------------------------------------------------------------------------------------------


def test_worlds_are_deterministic_and_never_overlap() -> None:
    assert generate_world(1).events == generate_world(1).events
    first, second = generate_world(1), generate_world(2)
    assert not first.labels.keys() & second.labels.keys()
    private = [{e.get("deviceId") for e in world.events} - {None} for world in (first, second)]
    assert not private[0] & private[1]


def test_data_contains_the_hard_cases() -> None:
    """If honest accounts never shared anything, "flag anyone with a link" would score 100% again."""
    worlds = [generate_world(seed) for seed in range(40)]
    scenarios = {name for world in worlds for name in world.scenario.values()}
    assert {"assisted_shop", "small_business", "family", *FRAUD_SCENARIOS} <= scenarios
    linked: dict[int, list[bool]] = {0: [], 1: []}
    for world in worlds:
        graph = build_graph(as_sanitized(world.events))
        touched = {member for pair in graph.pair_links for member in pair}
        for index, account in enumerate(graph.accounts):
            linked[world.labels[account]].append(index in touched)
    assert np.mean(linked[0]) > 0.3, "many honest accounts must share identifiers"
    assert np.mean(linked[1]) < 0.99, "some fraud must leave no link"


# Graph and features ------------------------------------------------------------------------------------------------


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.integers(0, 7), st.integers(0, 4), st.integers(0, 4)), min_size=1, max_size=25))
def test_pair_links_match_a_brute_force_projection(rows: list[tuple[int, int, int]]) -> None:
    events = [event(n, f"a{account}", device=f"d{device}", ip=f"i{ip}") for n, (account, device, ip) in enumerate(rows)]
    graph = build_graph(events)
    expected: dict[tuple[int, int], dict[str, int]] = {}
    for relation in ("device", "ip"):
        users: dict[str, set[int]] = {}
        for item in events:
            users.setdefault(item[f"{relation}Token"], set()).add(graph.index[item["accountToken"]])
        for members in users.values():
            for pair in combinations(sorted(members), 2):
                counts = expected.setdefault(pair, {})
                counts[relation] = counts.get(relation, 0) + 1
    assert graph.pair_links == expected


@settings(max_examples=30, deadline=None)
@given(st.randoms(use_true_random=False))
def test_scores_do_not_depend_on_event_order(random: Any) -> None:
    events = as_sanitized(generate_world(3, accounts=30).events)
    shuffled = random.sample(events, len(events))
    np.testing.assert_allclose(MODEL.score(events).scores, MODEL.score(shuffled).scores, atol=1e-12)


def test_hub_identifiers_cost_linear_not_quadratic_work() -> None:
    events = [event(n, f"a{n}", ip="carrier") for n in range(5_000)]
    started = time.perf_counter()
    graph = build_graph(events)
    assert graph.pair_links == {} and len(graph.relations["ip"].account) == 5_000
    assert time.perf_counter() - started < 1.0
    assert PAIR_LINK_CAP["ip"] < 5_000


def test_messages_exclude_the_account_itself_and_damp_hubs() -> None:
    graph = build_graph([event(n, account, card="c") for n, account in enumerate("ab")] + [event(9, "z", card="own")])
    hidden = np.array([[1.0], [3.0], [100.0]])
    # Two users: each receives the other's value, weighted 1 / log2(3). A private card sends nothing.
    np.testing.assert_allclose(relation_messages(hidden, graph.relations["card"]), np.array([[3.0], [1.0], [0.0]]) / np.log2(3))


def test_burst_counts_only_other_accounts_on_the_same_strong_identifier() -> None:
    events = [
        event(1, "a", 0, card="c"),
        event(2, "b", 5, card="c"),
        event(3, "b", 40, card="c"),
        event(4, "a", 1, ip="i"),
        event(5, "c", 1, ip="i"),
    ]
    rates = build_features(events, build_graph(events))[:, FEATURES.index("shared_burst_rate")]
    np.testing.assert_allclose(rates, [0.5, 0.5, 0.0])


# Bundle ------------------------------------------------------------------------------------------------------------


def test_bundle_refuses_modified_files(tmp_path: Path) -> None:
    copy = tmp_path / "bundle"
    shutil.copytree(ARTIFACTS, copy)
    load_bundle(copy)
    (copy / "metadata.json").write_text((copy / "metadata.json").read_text().replace('"syntheticOnly": true', '"syntheticOnly": false'))
    with pytest.raises(BundleError, match="Checksum mismatch"):
        load_bundle(copy)
    (copy / "weights.npz").unlink()
    with pytest.raises(BundleError, match="Incomplete"):
        load_bundle(copy)


def test_serving_never_imports_training_libraries() -> None:
    code = "import sys, model_pipeline.analysis; sys.exit(any(name in sys.modules for name in ('torch', 'sklearn')))"
    assert subprocess.run([sys.executable, "-c", code], cwd=ARTIFACTS.parents[2], check=False).returncode == 0


def test_api_and_workflow_code_run_without_numpy() -> None:
    code = "import sys; sys.modules['numpy'] = None; import backend.functions.api.app, backend.functions.workflow.app"
    assert subprocess.run([sys.executable, "-c", code], cwd=ARTIFACTS.parents[2], check=False).returncode == 0


def test_numpy_serving_matches_torch_training() -> None:
    torch = pytest.importorskip("torch", reason="training extras are not installed")
    from model_pipeline.serving import forward
    from model_pipeline.train import TorchSage, load_split, torch_adjacency

    split = load_split(range(5, 6))
    torch.manual_seed(0)
    network = TorchSage(len(FEATURES)).eval()
    with torch.no_grad():
        expected = network(torch.tensor(split.rows, dtype=torch.float32), torch_adjacency(split)).numpy()
    np.testing.assert_allclose(forward(network.export(), split.rows, split.graphs[0]), expected, rtol=1e-3, atol=1e-3)


# Quality gate ------------------------------------------------------------------------------------------------------


def test_shipped_bundle_still_performs_on_fresh_worlds() -> None:
    """Regression gate on seeds used by no split. Bounds sit below the measured test values on purpose."""
    labels, scores, in_case = [], [], []
    for seed in range(90_000, 90_040):
        world = generate_world(seed)
        scored = MODEL.score(as_sanitized(world.events))
        members = {member for ring in reviewable_rings(scored) for member in ring}
        labels += [world.labels[account] for account in scored.graph.accounts]
        scores += scored.scores.tolist()
        in_case += [index in members for index in range(len(scored.scores))]
    truth, flagged = np.array(labels), np.array(in_case)
    precision, recall = precision_recall(truth, flagged)
    assert average_precision(truth, np.array(scores)) > 0.72
    assert precision > 0.62 and recall > 0.62
    assert flagged[truth == 0].mean() < 0.04


# Analysis ----------------------------------------------------------------------------------------------------------


def ring(size: int, start: int = 0, **tokens: str) -> list[dict[str, Any]]:
    return [
        event(start + n * 3 + k, f"m{start + n}", n * 3 + k, vpa="v", contact="p", device=f"d{start + n}", **tokens)
        for n in range(size)
        for k in range(3)
    ]


def test_ring_becomes_one_case_with_faithful_evidence() -> None:
    result = analyze(MODEL, ring(5))
    assert [len(item["members"]) for item in result["rings"]] == [5]
    found = result["rings"][0]
    assert found["pattern"] == "multi_identifier_ring"
    shared = {item["attributes"]["relation"]: item["attributes"] for item in found["evidence"] if item["sourceType"] == "shared_identifier"}
    assert shared["vpa"] == {"relation": "vpa", "accounts": 5, "identifiers": 1, "widestUse": 5}
    assert "device" not in shared
    for item in found["evidence"]:
        if item["sourceType"] == "model_counterfactual":
            hidden = MODEL.without_relation(ring(5), item["attributes"]["relation"]).mean()
            assert item["attributes"]["scoreWithout"] == pytest.approx(hidden, abs=1e-4)


def test_strangers_at_a_popular_merchant_do_not_merge_two_rings() -> None:
    """Both rings and fifteen honest customers pay the same shop. That must not turn two rings into one."""
    first, second = ring(5, beneficiary="shop"), ring(5, start=50, beneficiary="shop")
    second = [{**item, "vpaToken": "v2", "contactToken": "p2"} for item in second]
    customers = [event(900 + n, f"c{n}", n, beneficiary="shop", device=f"c{n}") for n in range(15)]
    result = analyze(MODEL, first + second + customers)
    assert [len(item["members"]) for item in result["rings"]] == [5, 5]
    assert all(link["sharedTypes"] != ["beneficiary"] for link in result["links"])


def test_rings_made_only_of_past_accounts_are_not_reopened() -> None:
    unrelated = [event(500 + n, "someone", n, device="own") for n in range(3)]
    assert analyze(MODEL, unrelated, history=ring(5))["rings"] == []
    assert analyze(MODEL, ring(5), history=unrelated)["rings"]


def test_counterfactual_removes_sharing_but_not_the_accounts_own_history() -> None:
    events = ring(4, card="c")
    full, hidden = build_graph(events), build_graph(events, frozenset({"card"}))
    before, after = build_features(events, full), build_features(events, hidden, frozenset({"card"}))
    own, shared = FEATURES.index("log_distinct_cards"), FEATURES.index("log_co_users_card")
    np.testing.assert_array_equal(before[:, own], after[:, own])
    assert (before[:, shared] > 0).all() and (after[:, shared] == 0).all()


def test_drift_index() -> None:
    reference = MODEL.bundle.metadata["referenceScores"]
    usual = np.concatenate([MODEL.score(as_sanitized(generate_world(seed).events)).scores for seed in range(95_000, 95_010)])
    assert population_stability_index(reference, usual) < 0.1
    assert population_stability_index(reference, np.full(200, 0.55)) > 0.2


# Metrics -----------------------------------------------------------------------------------------------------------


def test_metric_helpers() -> None:
    labels, scores = np.array([1, 0, 1, 0]), np.array([0.9, 0.8, 0.7, 0.1])
    assert average_precision(labels, scores) == pytest.approx((1 + 2 / 3) / 2)
    assert average_precision(np.array([1, 0]), np.array([0.5, 0.5])) == pytest.approx(0.5), "ties must not look like skill"
    assert threshold_for_precision(labels, scores, 0.6) == pytest.approx(0.7)
    assert threshold_for_precision(labels, scores, 0.99) == pytest.approx(0.9)
