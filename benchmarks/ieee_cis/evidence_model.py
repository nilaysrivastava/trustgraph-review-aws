"""Time-forward evidence propagation for payment fraud, developed on IEEE-CIS.

First tuning round. It never loads the test weeks.

python evidence_model.py DATA_DIR OUT.json [--quick]

Rungs, each adding to the one before:
  raw       every published column of the payment
  history   how this payment differs from the past of the same client, card, device and network
  evidence  confirmed fraud on shared identifiers, usable only DELAY days after it happened (after ATLAS, arXiv 2509.20339)
  spread    first-stage risk of linked accounts' earlier payments (after BGNN, ICLR 2021, and GADBench, NeurIPS 2023).
            Every first-stage score comes from a model trained on strictly earlier weeks.
"""

from __future__ import annotations

import json
import sys
import time
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import real_data as rd
import xgboost as xgb
from sklearn.metrics import average_precision_score, roc_auc_score

DAY = 86_400
DELAY = 30 * DAY
TEST = range(20, 26)
FOLDS = [(8, range(10, 13)), (11, range(13, 16)), (14, range(16, 19))]  # (last training week, scored weeks)
BLOCK = 3  # weeks per first-stage block
HIGH = 0.2
PRIOR_RATE, PRIOR_WEIGHT = 0.035, 10.0
RUNGS = ("raw", "history", "evidence", "spread")
PROFILE = [
    "C1",
    "C2",
    "C5",
    "C6",
    "C9",
    "C11",
    "C13",
    "C14",
    "D2",
    "D4",
    "D10",
    "D11",
    "D15",
    "dist1",
    "V258",
    "V294",
    "V306",
    "V307",
    "V310",
]
QUICK = "--quick" in sys.argv


def cuda() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except ImportError:
        return False


PARAMS: dict[str, Any] = {
    "objective": "binary:logistic",
    "eval_metric": "aucpr",
    "learning_rate": 0.03,
    "max_depth": 10,
    "min_child_weight": 3,
    "subsample": 0.8,
    "colsample_bytree": 0.4,
    "reg_lambda": 2.0,
    "max_bin": 256,
    "tree_method": "hist",
    "device": "cuda" if cuda() else "cpu",
}


class Timeline:
    """Past-only sums per identifier. Rows must be in time order; every query looks strictly before the row."""

    def __init__(self, codes: np.ndarray, seconds: np.ndarray) -> None:
        self.codes, self.seconds, self.size = codes, seconds, len(codes)
        self.missing = codes < 0
        self.order = np.argsort(codes, kind="stable")
        self.span = int(seconds.max()) + 1
        self.key = (codes[self.order].astype(np.int64) + 1) * self.span + seconds[self.order]
        self.base = (codes.astype(np.int64) + 1) * self.span
        self.start = np.searchsorted(self.key, self.base, "left")
        self.here = np.empty(self.size, dtype=np.int64)
        self.here[self.order] = np.arange(self.size)

    def since(self, window: int) -> np.ndarray:
        return np.searchsorted(self.key, self.base + np.maximum(self.seconds - window, 0), "left")

    def until(self, delay: int) -> np.ndarray:
        """End of the part of the past that is at least `delay` old."""
        old = self.seconds - delay
        end = np.searchsorted(self.key, self.base + np.maximum(old, 0), "right")
        return np.where(old < 0, self.start, np.minimum(end, self.here))

    def total(self, values: np.ndarray, first: np.ndarray, last: np.ndarray) -> np.ndarray:
        prefix = np.concatenate([[0.0], np.cumsum(values[self.order], dtype=np.float64)])
        return prefix[last] - prefix[first]

    def hide(self, values: np.ndarray) -> np.ndarray:
        return np.where(self.missing, np.nan, values).astype(np.float32)

    @cached_property
    def previous_gap(self) -> np.ndarray:
        before = np.maximum(self.here - 1, 0)
        gap = self.seconds - self.seconds[self.order][before]
        return self.hide(np.where(self.here > self.start, gap, np.nan))


def codes(values: pd.Series) -> np.ndarray:
    return pd.factorize(values)[0].astype(np.int64)


class Payments:
    def __init__(self, frame: pd.DataFrame, shuffle: bool = False) -> None:
        """`shuffle` is a control: link identifiers are dealt to random payments of the same week, so real links are gone."""
        frame = frame.sort_values(["TransactionDT", "TransactionID"], kind="stable").reset_index(drop=True)
        self.frame, self.week = frame, frame.week.to_numpy()
        self.label = frame.isFraud.to_numpy().astype(np.int64)
        self.seconds = frame.TransactionDT.to_numpy().astype(np.int64)
        self.account = codes(frame.account)
        amount = frame.TransactionAmt.round(3)
        names = {
            "client": rd.joined(frame, ["card1", "addr1", "opened"], ["card1", "opened"]),
            "cardaddr": rd.joined(frame, ["card1", "addr1"], ["card1", "addr1"]),
            "card": frame.cardToken,
            "device": frame.deviceToken,
            "network": frame.ipToken,
            "email": rd.joined(frame, ["P_emaildomain", "addr1", "card2"], ["P_emaildomain", "addr1"]),
            "price": rd.joined(frame.assign(price=amount), ["ProductCD", "price", "card3", "card5"], ["ProductCD"]),
        }
        coded = {name: codes(value) for name, value in names.items()}
        if shuffle:
            rng = np.random.default_rng(0)
            for name in coded:
                for week in np.unique(self.week) if name != "client" else ():
                    rows = np.flatnonzero((self.week == week) & (coded[name] >= 0))
                    coded[name][rows] = coded[name][rng.permutation(rows)]
        self.lines = {name: Timeline(value, self.seconds) for name, value in coded.items()}
        self.links = [name for name in names if name != "client"]
        client = self.lines["client"].codes
        self.pairs = {}  # same identifier and same client, so that a client's own past can be subtracted
        for name in self.links:
            both = pd.Series(self.lines[name].codes * (client.max() + 2) + client + 1).where(self.lines[name].codes >= 0)
            self.pairs[name] = Timeline(codes(both), self.seconds)

    def raw(self) -> pd.DataFrame:
        drop = {"TransactionID", "TransactionDT", "isFraud", "week", "account", "opened", "deviceToken", "cardToken", "ipToken"}
        table = {}
        for column in self.frame.columns:
            if column in drop:
                continue
            value = self.frame[column]
            if pd.api.types.is_numeric_dtype(value):
                table[column] = value.to_numpy(dtype=np.float32, na_value=np.nan)
            else:
                code = codes(value).astype(np.float32)
                table[column] = np.where(code < 0, np.nan, code)
        table["hour"] = ((self.seconds // 3600) % 24).astype(np.float32)
        table["cents"] = np.round((self.frame.TransactionAmt % 1).to_numpy(), 3).astype(np.float32)
        return pd.DataFrame(table).astype(np.float32)

    def history(self) -> pd.DataFrame:
        table = {}
        amount = self.frame.TransactionAmt.to_numpy().astype(np.float64)
        ones = np.ones(len(amount))
        for name, line in self.lines.items():
            count = (line.here - line.start).astype(np.float64)
            table[f"{name}_seen"] = line.hide(count)
            table[f"{name}_day"] = line.hide(line.here - line.since(DAY))
            table[f"{name}_week"] = line.hide(line.here - line.since(7 * DAY))
            table[f"{name}_gap"] = line.previous_gap
            mean = line.total(amount, line.start, line.here) / np.maximum(count, 1)
            square = line.total(amount**2, line.start, line.here) / np.maximum(count, 1)
            spread = np.sqrt(np.maximum(square - mean**2, 0))
            table[f"{name}_amount_ratio"] = line.hide(np.where(count > 0, amount / np.maximum(mean, 0.01), np.nan))
            table[f"{name}_amount_z"] = line.hide(np.where(count > 1, (amount - mean) / (spread + 1.0), np.nan))
        for name, pair in self.pairs.items():
            line, first = self.lines[name], (pair.here == pair.start).astype(np.float64)
            table[f"{name}_clients"] = line.hide(line.total(first, line.start, line.here))
            table[f"{name}_clients_week"] = line.hide(line.total(first, line.since(7 * DAY), line.here))
            table[f"{name}_others_day"] = line.hide((line.here - line.since(DAY)) - (pair.here - pair.since(DAY)))
        client = self.lines["client"]
        for column in PROFILE:
            if column in self.frame:
                value = self.frame[column].to_numpy(dtype=np.float64, na_value=np.nan)
                known = np.isfinite(value)
                count = client.total(ones * known, client.start, client.here)
                mean = client.total(np.where(known, value, 0), client.start, client.here) / np.maximum(count, 1)
                table[f"client_{column}_change"] = client.hide(np.where(count > 0, value - mean, np.nan))
        return pd.DataFrame(table)

    def evidence(self, last_label_week: int, delay: int = DELAY) -> pd.DataFrame:
        """Confirmed fraud on each identifier. Labels after `last_label_week`, or younger than `delay`, are unknown."""
        fraud = (self.label * (self.week <= last_label_week)).astype(np.float64)
        table, others_total = {}, np.zeros(len(fraud))
        for name, line in self.lines.items():
            end = line.until(delay)
            bad, seen = line.total(fraud, line.start, end), (end - line.start).astype(np.float64)
            table[f"{name}_fraud"] = line.hide(bad)
            table[f"{name}_fraud_rate"] = line.hide((bad + PRIOR_RATE * PRIOR_WEIGHT) / (seen + PRIOR_WEIGHT))
            position = np.maximum.accumulate(np.where(fraud[line.order] > 0, np.arange(line.size), -1))
            latest = np.where(end > line.start, position[np.maximum(end - 1, 0)], -1)
            age = self.seconds - self.seconds[line.order][np.maximum(latest, 0)]
            table[f"{name}_fraud_age"] = line.hide(np.where(latest >= line.start, age, np.nan))
            if name in self.pairs:
                pair = self.pairs[name]
                stop = pair.until(delay)
                bad_others = bad - pair.total(fraud, pair.start, stop)
                seen_others = seen - (stop - pair.start)
                rate = (bad_others + PRIOR_RATE * PRIOR_WEIGHT) / (seen_others + PRIOR_WEIGHT)
                table[f"{name}_others_fraud"] = line.hide(bad_others)
                table[f"{name}_others_fraud_rate"] = line.hide(rate)
                others_total += np.where(line.missing, 0, bad_others / np.log2(2 + seen_others))
        table["others_fraud_total"] = others_total.astype(np.float32)
        return pd.DataFrame(table)

    def spread(self, risk: np.ndarray) -> pd.DataFrame:
        """What earlier payments of linked accounts looked like to the first-stage model. Uses scores, not labels."""
        known = np.isfinite(risk)
        value, high = np.where(known, risk, 0.0), (known & (risk > HIGH)).astype(np.float64)
        table: dict[str, np.ndarray] = {"own_risk": risk.astype(np.float32)}
        client = self.lines["client"]
        count = client.total(known.astype(np.float64), client.start, client.here)
        table["client_risk"] = client.hide(
            np.where(count > 0, client.total(value, client.start, client.here) / np.maximum(count, 1), np.nan)
        )
        table["client_high"] = client.hide(client.total(high, client.start, client.here))
        for name, pair in self.pairs.items():
            line = self.lines[name]
            for label, window in (("week", 7 * DAY), ("month", 30 * DAY)):
                a, b = line.since(window), pair.since(window)

                # every linked payment in the window, minus the client's own
                count, total, risky = (
                    line.total(v, a, line.here) - pair.total(v, b, pair.here) for v in (known.astype(np.float64), value, high)
                )
                table[f"{name}_risk_{label}"] = line.hide(np.where(count > 0, total / np.maximum(count, 1), np.nan))
                table[f"{name}_high_{label}"] = line.hide(risky)
        return pd.DataFrame(table)


def fit(rows: np.ndarray, labels: np.ndarray, rounds: int, seed: int = 0) -> xgb.Booster:
    return xgb.train(PARAMS | {"seed": seed}, xgb.QuantileDMatrix(rows, labels, max_bin=256), rounds)


def score(model: xgb.Booster, rows: np.ndarray, rounds: int = 0) -> np.ndarray:
    return model.predict(xgb.DMatrix(rows), iteration_range=(0, rounds)).astype(np.float64)


def forward_risk(rows: np.ndarray, payments: Payments, last_train: int, rounds: int, cache: dict[int, np.ndarray]) -> np.ndarray:
    """First-stage scores where each block is scored by a model trained on earlier weeks only."""
    week, risk = payments.week, np.full(len(rows), np.nan)
    for first in range(BLOCK, last_train + 1, BLOCK):
        block = (week >= first) & (week < first + BLOCK)
        if first not in cache:
            past = week < first
            cache[first] = score(fit(rows[past], payments.label[past], rounds), rows[block])
        inside = block & (week <= last_train)
        risk[inside] = cache[first][inside[block]]
    past, later = week <= last_train, week > last_train
    risk[later] = score(fit(rows[past], payments.label[past], rounds), rows[later])
    return risk


def account_weeks(payments: Payments, mask: np.ndarray, scores: np.ndarray) -> pd.DataFrame:
    """An account's week is as risky as its riskiest payment. `scores` covers only the masked rows."""
    table = pd.DataFrame({"week": payments.week[mask], "account": payments.account[mask], "label": payments.label[mask], "score": scores})
    return table.groupby(["week", "account"], sort=True).max().reset_index()


def metrics(payments: Payments, mask: np.ndarray, scores: np.ndarray) -> dict[str, float]:
    table, label = account_weeks(payments, mask, scores), payments.label[mask]
    return {
        "accountPrAuc": round(float(average_precision_score(table.label, table.score)), 4),
        "accountRocAuc": round(float(roc_auc_score(table.label, table.score)), 4),
        "paymentPrAuc": round(float(average_precision_score(label, scores)), 4),
        "paymentRocAuc": round(float(roc_auc_score(label, scores)), 4),
    }


def rung_tables(
    payments: Payments, last_train: int, first_rounds: int, cache: dict[int, np.ndarray], delay: int = DELAY
) -> dict[str, np.ndarray]:
    raw, history = payments.raw(), payments.history()
    evidence = payments.evidence(last_train, delay)
    base = np.hstack([raw.to_numpy(np.float32), history.to_numpy(np.float32), evidence.to_numpy(np.float32)])
    risk = forward_risk(base, payments, last_train, first_rounds, cache)
    spread = payments.spread(risk).to_numpy(np.float32)
    n_raw, n_history = raw.shape[1], raw.shape[1] + history.shape[1]
    return {"raw": base[:, :n_raw], "history": base[:, :n_history], "evidence": base, "spread": np.hstack([base, spread])}


def develop(payments: Payments) -> dict[str, Any]:
    checkpoints = (10, 20) if QUICK else (400, 800, 1200, 1600)
    report: dict[str, Any] = {"folds": [], "device": PARAMS["device"]}
    for last_train, scored in FOLDS:
        # Labels are frozen per fold, so first-stage blocks cannot be shared between folds.
        tables = rung_tables(payments, last_train, 20 if QUICK else 500, {})
        train, held = payments.week <= last_train, np.isin(payments.week, scored)
        fold: dict[str, Any] = {"trainedTo": last_train, "scored": [scored.start, scored.stop - 1]}
        for rung in RUNGS:
            model = fit(tables[rung][train], payments.label[train], checkpoints[-1])
            fold[rung] = {str(n): metrics(payments, held, score(model, tables[rung][held], n)) for n in checkpoints}
            rd.log(f"fold to week {last_train} {rung} ({tables[rung].shape[1]} columns): {json.dumps(fold[rung])}")
        report["folds"].append(fold)
    report["mean"] = {
        rung: {str(n): round(float(np.mean([f[rung][str(n)]["accountPrAuc"] for f in report["folds"]])), 4) for n in checkpoints}
        for rung in RUNGS
    }
    return report


def main() -> None:
    started = time.time()
    folder, output = Path(sys.argv[1]), Path(sys.argv[2])
    frame = rd.load(folder)
    frame = frame[frame.week < TEST.start - 1]  # test weeks are not even in memory while choosing settings
    report = develop(Payments(frame))
    report["seconds"] = round(time.time() - started)
    output.write_text(json.dumps(report, indent=1))
    print("DEV_BEGIN\n" + json.dumps(report["mean"], indent=1) + f"\nseconds {report['seconds']}\nDEV_END")


if __name__ == "__main__":
    main()
