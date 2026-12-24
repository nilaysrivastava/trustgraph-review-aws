"""One scoring of the test weeks with settings frozen on earlier weeks.

python final_test.py DATA_DIR OUT.json [--quick]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import evidence_model as em
import numpy as np
import pandas as pd
import real_data as rd
import round_two as r2
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score

from model_pipeline.evaluate import expected_calibration_error, threshold_for_precision

# Frozen after round two: best features there were raw + own_evidence; CatBoost and TabM did not improve the tree blend.
# Kind, settings, rounds.
MEMBERS: list[tuple[str, dict[str, Any], int]] = [
    ("xgb", {}, 500),
    ("xgb", {"max_depth": 8, "min_child_weight": 10, "colsample_bytree": 0.25, "reg_lambda": 5.0}, 500),
    ("xgb", {"max_depth": 12, "min_child_weight": 5, "colsample_bytree": 0.2, "colsample_bynode": 0.5}, 500),
]
RAW_MEMBERS = [(kind, settings, 800) for kind, settings, _ in MEMBERS]  # raw columns scored best with longer training
FEATURES = "own_evidence"
LAST, TEST = 18, em.TEST
TUNE_LAST, TUNE = 14, range(16, 19)  # only for the alert threshold and the calibration curve
QUICK = r2.QUICK
DRAWS = 30 if QUICK else 400


def blend(rows: np.ndarray, label: np.ndarray, held: np.ndarray, categorical: list[int], members: list[Any]) -> np.ndarray:
    parts = []
    for kind, settings, rounds in members:
        n = (2 if kind == "tabm" else 20) if QUICK else rounds
        if kind == "xgb":
            scores = r2.boosted(rows, label, held, [n], **settings)
        elif kind == "cat":
            scores = r2.cat(rows, label, held, [n])
        else:
            scores = r2.tabm(rows, label, held, categorical, [n])
        parts.append(r2.logit(scores[n]))
    return 1 / (1 + np.exp(-np.mean(parts, axis=0)))


def main() -> None:
    started = time.time()
    frame = rd.load(Path(sys.argv[1]))
    payments, control = em.Payments(frame), em.Payments(frame, shuffle=True)
    raw = payments.raw()
    base = raw.to_numpy(np.float32)
    categorical = [i for i, c in enumerate(raw) if c in payments.frame and not pd.api.types.is_numeric_dtype(payments.frame[c])]
    test = np.isin(payments.week, TEST)

    def table(which: str, last_label: int, source: em.Payments = payments, delay: int = em.DELAY) -> np.ndarray:
        if which == "raw":
            return base
        evidence = source.evidence(last_label, delay)
        own = [c for c in evidence if c.startswith("client")]
        keep = {"own_evidence": own, "link_evidence": [c for c in evidence if c not in own], "all_evidence": list(evidence)}[which]
        return np.hstack([base, evidence[keep].to_numpy(np.float32)])

    def run(name: str, rows: np.ndarray, last_train: int = LAST, held: np.ndarray = test, members: list[Any] = MEMBERS) -> np.ndarray:
        train = payments.week <= last_train
        scores = blend(rows[train], payments.label[train], rows[held], categorical, members)
        rd.log(f"{name} done")
        return scores

    scores = {
        "raw_single_xgb": r2.boosted(
            base[payments.week <= LAST], payments.label[payments.week <= LAST], base[test], [20 if QUICK else 1200]
        )[20 if QUICK else 1200],
        "raw": run("raw", base, members=RAW_MEMBERS),
        "own_evidence": run("own_evidence", table("own_evidence", LAST)),
        "link_evidence": run("link_evidence", table("link_evidence", LAST)),
        "all_evidence": run("all_evidence", table("all_evidence", LAST)),
        "shuffled_links": run("shuffled_links", table("all_evidence", LAST, control)),
        "sixty_day_delay": run("sixty_day_delay", table(FEATURES, LAST, delay=60 * em.DAY)),
        "labels_keep_arriving": run("labels_keep_arriving", table(FEATURES, 99)),  # as in production: test labels count once 30 days old
        "training_labels_also_30_days_late": run("strict", table(FEATURES, 15), last_train=15),
    }

    # Alert threshold and calibration come from weeks before the test.
    held = np.isin(payments.week, TUNE)
    tuned = run("threshold", table(FEATURES, TUNE_LAST), TUNE_LAST, held)
    tune_table = em.account_weeks(payments, held, tuned)
    threshold = threshold_for_precision(tune_table.label.to_numpy(), tune_table.score.to_numpy(), 0.80)
    platt = LogisticRegression(C=1e6).fit(r2.logit(tune_table.score.to_numpy())[:, None], tune_table.label)

    tables = {name: em.account_weeks(payments, test, s) for name, s in scores.items()}
    first = next(iter(tables.values()))
    label, week = first.label.to_numpy(), first.week.to_numpy()
    cards = pd.Series(payments.frame.card1.to_numpy(), index=payments.account).groupby(level=0).first()
    cluster = pd.factorize(cards.loc[first.account].to_numpy())[0]
    first_week = pd.Series(payments.week).groupby(payments.account).min()
    fresh = first_week.loc[first.account].to_numpy() >= TEST.start
    fraud_week = pd.Series(np.where(payments.label > 0, payments.week, 999)).groupby(payments.account).min()
    clean = fraud_week.loc[first.account].to_numpy() >= week
    draw = np.random.default_rng(1).poisson(1.0, (DRAWS, cluster.max() + 1))[:, cluster]
    samples, clean_samples, results = {}, {}, {}
    for name, result in tables.items():
        value = result.score.to_numpy()
        top = np.argsort(-value, kind="stable")[: max(1, len(value) // 100)]
        samples[name] = rd.weighted_ap(label, value, draw)
        clean_samples[name] = rd.weighted_ap(label[clean], value[clean], draw[:, clean])
        results[name] = em.metrics(payments, test, scores[name]) | {
            "prAuc95": rd.interval(samples[name]),
            "firstFraudPrAuc": round(float(average_precision_score(label[clean], value[clean])), 4),
            "firstFraudPrAuc95": rd.interval(clean_samples[name]),
            "newAccountPrAuc": round(float(average_precision_score(label[fresh], value[fresh])), 4),
            "newAccountRocAuc": round(float(roc_auc_score(label[fresh], value[fresh])), 4),
            "precisionTop1Percent": round(float(label[top].mean()), 4),
            "recallTop1Percent": round(float(label[top].sum() / label.sum()), 4),
        }
    value = tables[FEATURES].score.to_numpy()
    flagged = value >= threshold
    calibrated = platt.predict_proba(r2.logit(value)[:, None])[:, 1]

    def gain(a: str, b: str) -> dict[str, list[float]]:
        return {"all": rd.interval(samples[a] - samples[b]), "firstFraud": rd.interval(clean_samples[a] - clean_samples[b])}

    output = {
        "headline": FEATURES,
        "members": MEMBERS,
        "quick": QUICK,
        "accountWeeks": len(label),
        "fraudRate": round(float(label.mean()), 4),
        "firstFraudSlice": {"accountWeeks": int(clean.sum()), "fraudRate": round(float(label[clean].mean()), 4)},
        "newAccountSlice": {"accountWeeks": int(fresh.sum()), "fraudRate": round(float(label[fresh].mean()), 4)},
        "results": results,
        "alerts": {
            "threshold": float(threshold),
            "precision": round(float(label[flagged].mean()), 4),
            "recall": round(float(label[flagged].sum() / label.sum()), 4),
            "shareFlagged": round(float(flagged.mean()), 4),
        },
        "calibrationError": round(expected_calibration_error(label, calibrated), 4),
        "byWeek": {str(w): round(float(average_precision_score(label[week == w], value[week == w])), 4) for w in TEST},
        "paired95": {
            "headline_minus_raw": gain(FEATURES, "raw"),
            "headline_minus_single_raw": gain(FEATURES, "raw_single_xgb"),
            "links_minus_raw": gain("link_evidence", "raw"),
            "own_minus_raw": gain("own_evidence", "raw"),
            "links_added_to_own": gain("all_evidence", "own_evidence"),
            "real_minus_shuffled_links": gain("all_evidence", "shuffled_links"),
            "blend_minus_single_on_raw": gain("raw", "raw_single_xgb"),
        },
        "seconds": round(time.time() - started),
    }
    Path(sys.argv[2]).write_text(json.dumps(output, indent=1))
    print("FINAL_BEGIN\n" + json.dumps(output, indent=1) + "\nFINAL_END")


if __name__ == "__main__":
    main()
