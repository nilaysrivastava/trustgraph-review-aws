"""Test TrustGraph on IEEE-CIS Fraud Detection (real, anonymised card payments with chargeback labels).

python real_data.py DATA_DIR OUTPUT_JSON [--quick]

One "scan" is one week of payments and the unit scored is an account in that week. Every choice below was fixed before
any score on the test weeks was seen. The dataset may not be redistributed: only aggregate results are written.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

from model_pipeline.evaluate import average_precision, expected_calibration_error, precision_recall, threshold_for_precision
from model_pipeline.features import FEATURES, OWN_FEATURES, build_features
from model_pipeline.graph import RELATIONS, STRONG_RELATIONS, build_graph
from model_pipeline.serving import RiskModel, forward, sigmoid
from model_pipeline.train import CO_USERS, Split, fit_sage, neighbour_rows, predict_sage

DAY = 86_400
START = datetime(2017, 12, 1, tzinfo=UTC)  # the real start date is hidden; only differences matter
WEEKS = {"train": range(0, 15), "validation": range(16, 19), "test": range(20, 26)}  # weeks 15 and 19 are gaps
TARGET_PRECISION = 0.80
REVIEW_SHARE = 0.01
SEEDS = 3


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def joined(frame: pd.DataFrame, columns: list[str], required: list[str]) -> pd.Series:
    """Join columns into one identifier; missing when any required part is missing."""
    text = frame[columns[0]].astype("string").fillna("-")
    for column in columns[1:]:
        text = text + "|" + frame[column].astype("string").fillna("-")
    return text.where(frame[required].notna().all(axis=1))


def load(folder: Path) -> pd.DataFrame:
    payments = pd.read_csv(folder / "train_transaction.csv")
    identity = pd.read_csv(folder / "train_identity.csv")
    frame = payments.merge(identity, on="TransactionID", how="left", validate="one_to_one")
    day = frame.TransactionDT // DAY
    frame["week"] = ((frame.TransactionDT - frame.TransactionDT.min()) // (7 * DAY)).astype(int)
    # No account id is published. D1 counts days since the card's first payment, so day - D1 is a stable opening date.
    frame["opened"] = (day - frame.D1).astype("Float64")
    frame["account"] = joined(frame, ["card1", "card2", "card3", "card5", "card6", "addr1", "opened"], ["card1"])
    frame["deviceToken"] = joined(frame, ["DeviceInfo", "id_30", "id_31", "id_33"], ["DeviceInfo", "id_31"])
    frame["cardToken"] = joined(frame, ["card1", "card2", "card3", "card4", "card5", "card6"], ["card1"])
    frame["ipToken"] = joined(frame, ["id_13", "id_17", "id_19", "id_20"], ["id_19", "id_20"])
    return frame.copy()


def as_events(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """The same sanitized shape the product stores. vpa, contact, email and beneficiary have no usable equivalent here."""
    columns = ["TransactionID", "TransactionDT", "account", "TransactionAmt", "deviceToken", "cardToken", "ipToken"]
    return [
        {
            "eventId": str(number),
            "occurredAt": (START + timedelta(seconds=int(seconds))).isoformat(),
            "accountToken": account,
            "amountPaise": round(amount * 100),
            "currency": "USD",
            "deviceToken": None if pd.isna(device) else device,
            "cardToken": None if pd.isna(card) else card,
            "ipToken": None if pd.isna(network) else network,
        }
        for number, seconds, account, amount, device, card, network in frame[columns].itertuples(index=False, name=None)
    ]


def graph_split(frame: pd.DataFrame, weeks: range) -> Split:
    rows, labels, worlds, accounts, graphs = [], [], [], [], []
    for week in weeks:
        part = frame[frame.week == week]
        if part.empty:
            continue
        events = as_events(part)
        graph = build_graph(events)
        fraud = part.groupby("account").isFraud.max()
        rows.append(build_features(events, graph))
        labels.append(fraud.loc[list(graph.accounts)].to_numpy())
        worlds.extend([week] * len(graph.accounts))
        accounts.extend(graph.accounts)
        graphs.append(graph)
    return Split(np.vstack(rows), np.concatenate(labels).astype(np.int64), worlds, np.array(["real"] * len(accounts)), accounts, graphs)


def shuffled_links(frame: pd.DataFrame) -> pd.DataFrame:
    """Control: hand each week's identifiers to random payments, keeping how often each one appears and who has one."""
    rng = np.random.default_rng(0)
    copy = frame.copy()
    for column in ("deviceToken", "cardToken", "ipToken"):
        values = copy[column].to_numpy(dtype=object, copy=True)
        for positions in copy.reset_index(drop=True).groupby("week").indices.values():
            present = positions[~pd.isna(values[positions])]
            values[present] = values[rng.permutation(present)]
        copy[column] = values
    return copy


def raw_table(frame: pd.DataFrame) -> pd.DataFrame:
    """Every published column, averaged (numbers) or first seen (categories) per account and week."""
    hidden = {"TransactionID", "TransactionDT", "isFraud", "week", "account", "opened", "deviceToken", "cardToken", "ipToken"}
    columns = [column for column in frame.columns if column not in hidden]
    numbers = {c: frame[c].astype("float32") for c in columns if pd.api.types.is_numeric_dtype(frame[c])}
    codes = {}
    for column in columns:
        if column not in numbers:
            code = pd.factorize(frame[column])[0].astype("float32")
            codes[column] = np.where(code < 0, np.nan, code)
    keys = [frame.week, frame.account]
    grouped = pd.DataFrame(numbers, index=frame.index).groupby(keys)
    table = grouped.mean().astype("float32")
    first = pd.DataFrame(codes, index=frame.index).groupby(keys).first().astype("float32")
    size = grouped.size().rename("payments").astype("float32")
    largest = frame.TransactionAmt.groupby(keys).max().rename("largest").astype("float32")
    return pd.concat([table, first, size, largest], axis=1)


def raw_rows(table: pd.DataFrame, split: Split) -> np.ndarray:
    return table.loc[pd.MultiIndex.from_arrays([split.world, split.group])].to_numpy()


def trees(rows: np.ndarray, labels: np.ndarray, rounds: int) -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(random_state=7, early_stopping=False, max_iter=rounds, learning_rate=0.05).fit(rows, labels)


def weighted_ap(labels: np.ndarray, scores: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Average precision for many weightings at once; `weights` is (rounds, accounts)."""
    order = np.argsort(-scores, kind="stable")
    last = np.flatnonzero(np.append(np.diff(scores[order]) != 0, True))
    result = []
    for weight in weights:
        w = weight[order]
        hits, seen = np.cumsum(w * labels[order])[last], np.cumsum(w)[last]
        result.append(np.sum(np.diff(np.append(0, hits)) / hits[-1] * hits / np.maximum(seen, 1)))
    return np.array(result)


def interval(values: np.ndarray) -> list[float]:
    return [round(float(v), 4) for v in np.percentile(values, [2.5, 97.5])]


def label_audit(frame: pd.DataFrame) -> dict[str, Any]:
    """Is fraud marked per payment or per account? Copied labels would flatter any model that links payments."""
    ordered = frame.sort_values("TransactionDT")
    groups = ordered.groupby("account").isFraud
    size, bad = groups.transform("size"), groups.transform("sum")
    earlier_fraud = groups.cumsum() - ordered.isFraud > 0
    totals = groups.agg(["size", "sum"])
    several = totals[(totals["size"] > 1) & (totals["sum"] > 0)]
    return {
        "payments": len(frame),
        "fraudRate": float(frame.isFraud.mean()),
        "accounts": int(frame.account.nunique()),
        "shareOfPaymentsFromAccountsSeenMoreThanOnce": float((size > 1).mean()),
        "fraudAccountsWithSeveralPayments": len(several),
        "ofThoseEveryPaymentIsFraud": float((several["size"] == several["sum"]).mean()),
        "fraudRateAfterAnEarlierFraudOnTheAccount": float(ordered.isFraud[earlier_fraud].mean()),
        "fraudRateOtherwise": float(ordered.isFraud[~earlier_fraud].mean()),
        "shareOfFraudThatFollowsEarlierFraudOnTheAccount": float(earlier_fraud[ordered.isFraud == 1].mean()),
        "coverage": {name: float(frame[f"{name}Token"].notna().mean()) for name in ("device", "card", "ip")},
        "largestAccountPayments": int(size.max()),
        "mixedAccountsShare": float(((bad > 0) & (bad < size)).mean()),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--quick", action="store_true", help="small models, for checking the code only")
    args = parser.parse_args()
    rounds, seeds, draws = (20, 1, 20) if args.quick else (400, SEEDS, 300)
    started = time.time()

    frame = load(args.data)
    audit = label_audit(frame)
    log(f"loaded {len(frame):,} payments; {json.dumps(audit)}")
    splits = {name: graph_split(frame, weeks) for name, weeks in WEEKS.items()}
    train, tune, test = splits["train"], splits["validation"], splits["test"]
    log(f"graphs built: { {name: len(split.labels) for name, split in splits.items()} }")
    control_frame = shuffled_links(frame)
    control = {name: graph_split(control_frame, weeks) for name, weeks in WEEKS.items()}
    del control_frame
    table = raw_table(frame)
    raw = {name: raw_rows(table, split) for name, split in splits.items()}
    log(f"raw table: {table.shape}")

    mean, std = train.rows.mean(axis=0), train.rows.std(axis=0)
    std[std == 0] = 1.0

    def z(split: Split) -> np.ndarray:
        return (split.rows - mean) / std

    scores: dict[str, tuple[np.ndarray, np.ndarray]] = {}  # name -> (validation, test)

    def linked(split: Split) -> np.ndarray:
        return neighbour_rows(split, z(split))

    strong = CO_USERS[: len(STRONG_RELATIONS)]
    scores["rule_shared_identifier"] = tuple(np.expm1(s.rows[:, strong]).max(axis=1) for s in (tune, test))

    shipped = RiskModel()
    s_mean, s_std = shipped._statistics

    def shipped_scores(split: Split) -> np.ndarray:
        parts = []
        for graph, start in zip(split.graphs, split.offsets, strict=False):
            rows = (split.rows[start : start + len(graph.accounts)] - s_mean) / s_std
            parts.append(forward(shipped.bundle.weights, rows, graph))
        calibration = shipped.bundle.metadata["calibration"]
        return sigmoid(calibration["slope"] * np.concatenate(parts) + calibration["intercept"])

    scores["shipped_model_not_retrained"] = (shipped_scores(tune), shipped_scores(test))
    log("rule and shipped model scored")

    own = [FEATURES.index(name) for name in OWN_FEATURES]
    model = trees(train.rows[:, own], train.labels, rounds)
    scores["trees_own_activity_only"] = tuple(model.predict_proba(s.rows[:, own])[:, 1] for s in (tune, test))
    linear = LogisticRegression(max_iter=2000).fit(z(train), train.labels)
    scores["logistic_graph_features"] = tuple(linear.predict_proba(z(s))[:, 1] for s in (tune, test))
    model = trees(linked(train), train.labels, rounds)
    scores["trees_graph_and_neighbour_features"] = tuple(model.predict_proba(linked(s))[:, 1] for s in (tune, test))
    log("graph-feature baselines trained")

    model = trees(raw["train"], train.labels, rounds)
    scores["trees_all_raw_columns"] = tuple(model.predict_proba(raw[name])[:, 1] for name in ("validation", "test"))
    model = trees(np.hstack([raw["train"], linked(train)]), train.labels, rounds)
    scores["trees_raw_plus_graph"] = tuple(
        model.predict_proba(np.hstack([raw[name], linked(splits[name])]))[:, 1] for name in ("validation", "test")
    )
    model = trees(np.hstack([raw["train"], linked(control["train"])]), train.labels, rounds)
    scores["trees_raw_plus_shuffled_graph"] = tuple(
        model.predict_proba(np.hstack([raw[name], linked(control[name])]))[:, 1] for name in ("validation", "test")
    )
    log("raw-column trees trained")

    fitted = []
    for seed in range(seeds):
        sage, tuned = fit_sage(train, z(train), tune, z(tune), seed)
        fitted.append((average_precision(tune.labels, tuned), tuned, predict_sage(sage, test, z(test))))
        log(f"GraphSAGE seed {seed}: validation PR-AUC {fitted[-1][0]:.4f}")
    best = max(fitted, key=lambda item: item[0])
    scores["relational_sage_retrained"] = (best[1], best[2])

    seen = set(frame.account[frame.week < WEEKS["test"].start])
    fresh = np.array([account not in seen for account in test.group])
    card = pd.factorize(pd.Series(test.group).str.split("|").str[0])[0]
    draw = np.random.default_rng(1).poisson(1.0, (draws, card.max() + 1))[:, card]  # resample cards, not payments
    results: dict[str, Any] = {}
    samples: dict[str, np.ndarray] = {}
    for name, (tuned, tested) in scores.items():
        threshold = threshold_for_precision(tune.labels, tuned, TARGET_PRECISION)
        precision, recall = precision_recall(test.labels, tested >= threshold)
        top = np.zeros(len(tested), dtype=bool)
        top[np.argsort(-tested, kind="stable")[: max(1, int(REVIEW_SHARE * len(tested)))]] = True
        samples[name] = weighted_ap(test.labels, tested, draw)
        results[name] = {
            "prAuc": average_precision(test.labels, tested),
            "prAuc95": interval(samples[name]),
            "prAucNewAccounts": average_precision(test.labels[fresh], tested[fresh]),
            "validationPrAuc": average_precision(tune.labels, tuned),
            "precisionAt80Target": precision,
            "recallAt80Target": recall,
            "precisionTop1Percent": precision_recall(test.labels, top)[0],
            "recallTop1Percent": precision_recall(test.labels, top)[1],
        }
    platt = LogisticRegression(C=1e6).fit(best[1][:, None], tune.labels)

    def gain(left: str, right: str) -> list[float]:
        return interval(samples[left] - samples[right])

    output = {
        "dataset": "IEEE-CIS Fraud Detection, train files",
        "quick": args.quick,
        "labels": audit,
        "splits": {
            name: {"weeks": [WEEKS[name].start, WEEKS[name].stop - 1], "accounts": len(s.labels), "fraudRate": float(s.labels.mean())}
            for name, s in splits.items()
        },
        "newTestAccounts": {"accounts": int(fresh.sum()), "fraudRate": float(test.labels[fresh].mean())},
        "linkedTestAccounts": {
            relation: float((test.rows[:, CO_USERS[i]] > 0).mean())
            for i, relation in enumerate(RELATIONS)
            if test.rows[:, CO_USERS[i]].any()
        },
        "results": results,
        "sageSeedPrAuc": [average_precision(test.labels, tested) for _, _, tested in fitted],
        "sageCalibrationError": expected_calibration_error(test.labels, platt.predict_proba(best[2][:, None])[:, 1]),
        "paired95": {
            "sage_minus_trees_same_information": gain("relational_sage_retrained", "trees_graph_and_neighbour_features"),
            "graph_trees_minus_own_activity": gain("trees_graph_and_neighbour_features", "trees_own_activity_only"),
            "raw_trees_minus_sage": gain("trees_all_raw_columns", "relational_sage_retrained"),
            "adding_graph_to_raw": gain("trees_raw_plus_graph", "trees_all_raw_columns"),
            "adding_shuffled_graph_to_raw": gain("trees_raw_plus_shuffled_graph", "trees_all_raw_columns"),
            "real_minus_shuffled_graph": gain("trees_raw_plus_graph", "trees_raw_plus_shuffled_graph"),
        },
        "seconds": round(time.time() - started),
        "versions": {"python": sys.version.split()[0], "numpy": np.__version__, "pandas": pd.__version__},
    }
    args.output.write_text(json.dumps(output, indent=1))
    print("RESULTS_BEGIN\n" + json.dumps(output, indent=1) + "\nRESULTS_END")


if __name__ == "__main__":
    main()
