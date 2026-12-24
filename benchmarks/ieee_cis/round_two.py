"""Second tuning round. Settings only; like round one it never loads the test weeks.

python round_two.py DATA_DIR OUT.json [--quick]

Folds now score six weeks ahead, as the final test does, so evidence ages the same way.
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
import torch
from sklearn.metrics import average_precision_score, roc_auc_score

FOLDS = [(8, range(10, 16)), (11, range(13, 19))]
QUICK = "--quick" in sys.argv
GPU = em.cuda()


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def mixed_delay_evidence(payments: em.Payments, last: int, train: np.ndarray) -> pd.DataFrame:
    """Train on evidence of varying age (30-60 days), because by the last scored week the newest label is that old."""
    options = [payments.evidence(last, days * em.DAY).to_numpy(np.float32) for days in (30, 45, 60)]
    pick = np.where(train, np.random.default_rng(0).integers(0, 3, len(train)), 0)
    columns = payments.evidence(last).columns
    return pd.DataFrame(np.choose(pick[:, None], options), columns=columns)


def report(payments: em.Payments, mask: np.ndarray, scores: np.ndarray, earlier: np.ndarray) -> dict[str, float]:
    result = em.metrics(payments, mask, scores)
    clean = ~earlier[mask]
    table = em.account_weeks(payments, np.flatnonzero(mask)[clean], scores[clean])
    result["firstFraudPrAuc"] = round(float(average_precision_score(table.label, table.score)), 4)
    result["firstFraudRocAuc"] = round(float(roc_auc_score(table.label, table.score)), 4)
    return result


def earlier_fraud(payments: em.Payments) -> np.ndarray:
    """True when the client already had fraud in an earlier week, whether or not the model was allowed to know."""
    first = pd.Series(np.where(payments.label > 0, payments.week, 999)).groupby(payments.account).transform("min")
    return first.to_numpy() < payments.week


def boosted(rows: np.ndarray, label: np.ndarray, held: np.ndarray, checkpoints: list[int], **changes: Any) -> dict[int, np.ndarray]:
    model = em.xgb.train(em.PARAMS | {"seed": 0} | changes, em.xgb.QuantileDMatrix(rows, label, max_bin=256), checkpoints[-1])
    return {n: em.score(model, held, n) for n in checkpoints}


def cat(rows: np.ndarray, label: np.ndarray, held: np.ndarray, checkpoints: list[int]) -> dict[int, np.ndarray]:
    from catboost import CatBoostClassifier, Pool

    model = CatBoostClassifier(
        iterations=checkpoints[-1],
        learning_rate=0.06,
        depth=8,
        l2_leaf_reg=5,
        verbose=False,
        random_seed=0,
        allow_writing_files=False,
        **({"task_type": "GPU", "devices": "0"} if GPU else {"thread_count": 4}),
    )
    model.fit(Pool(rows, label))
    return {n: model.predict_proba(rows_, ntree_end=n)[:, 1] for n in checkpoints for rows_ in [held]}


class TabM(torch.nn.Module):
    """Small TabM (Gorishniy et al., ICLR 2025): `k` MLPs that share weights and differ by cheap element-wise adapters."""

    def __init__(self, width: int, hidden: int = 512, k: int = 16, dropout: float = 0.25) -> None:
        super().__init__()
        sizes = [width, hidden, hidden, hidden]
        self.layers = torch.nn.ModuleList(torch.nn.Linear(a, b) for a, b in zip(sizes, sizes[1:], strict=False))
        self.into = torch.nn.ParameterList(
            [torch.nn.Parameter(torch.randint(0, 2, (k, width)).float() * 2 - 1)]
            + [torch.nn.Parameter(torch.ones(k, hidden)) for _ in range(2)]
        )
        self.out = torch.nn.ParameterList(torch.nn.Parameter(torch.ones(k, hidden)) for _ in range(3))
        self.drop = torch.nn.Dropout(dropout)
        self.head = torch.nn.Parameter(torch.randn(k, hidden) * 0.01)
        self.bias = torch.nn.Parameter(torch.full((k,), -3.0))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x[:, None, :]
        for layer, a, b in zip(self.layers, self.into, self.out, strict=True):
            x = self.drop(torch.relu(layer(x * a) * b))
        return (x * self.head).sum(-1) + self.bias


class Scaler:
    """Rank-to-normal numbers, one-hot common categories, plus a flag for each distinct missing pattern. Fitted on training rows."""

    def __init__(self, rows: np.ndarray, categorical: list[int]) -> None:
        sample = rows[np.random.default_rng(0).choice(len(rows), min(len(rows), 60_000), replace=False)]
        self.numeric = [i for i in range(rows.shape[1]) if i not in categorical and np.nanstd(sample[:, i]) > 0]
        self.knots = {}
        for i in self.numeric:
            known = sample[np.isfinite(sample[:, i]), i]
            self.knots[i] = np.unique(np.quantile(known, np.linspace(0, 1, 129))) if len(known) else np.zeros(1)
        self.levels = {i: pd.Series(sample[:, i]).value_counts().index[:20].to_numpy() for i in categorical}
        patterns, self.flags = set(), []
        for i in self.numeric:
            missing = np.isnan(sample[:, i])
            if missing.any() and missing.tobytes() not in patterns:
                patterns.add(missing.tobytes())
                self.flags.append(i)

    def __call__(self, rows: np.ndarray) -> np.ndarray:
        parts = []
        for i in self.numeric:
            rank = np.interp(rows[:, i], self.knots[i], np.linspace(-1.7, 1.7, len(self.knots[i])))
            parts.append(np.where(np.isfinite(rows[:, i]), rank, 0).astype(np.float32))
        parts += [np.isnan(rows[:, i]).astype(np.float32) for i in self.flags]
        parts += [(rows[:, i] == level).astype(np.float32) for i, levels in self.levels.items() for level in levels]
        return np.column_stack(parts)


def tabm(rows: np.ndarray, label: np.ndarray, held: np.ndarray, categorical: list[int], epochs: list[int]) -> dict[int, np.ndarray]:
    torch.manual_seed(0)
    device = "cuda" if GPU else "cpu"
    scale = Scaler(rows, categorical)
    x, y = torch.tensor(scale(rows)).to(device), torch.tensor(label, dtype=torch.float32).to(device)
    z = torch.tensor(scale(held)).to(device)
    model = TabM(x.shape[1], 64 if QUICK else 512).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1.5e-3, weight_decay=3e-4)
    batch, result = (256 if QUICK else 2048), {}
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 1.5e-3, total_steps=epochs[-1] * (len(x) // batch + 1), pct_start=0.1)
    for epoch in range(1, epochs[-1] + 1):
        model.train()
        for index in torch.randperm(len(x), device=device).split(batch):
            optimizer.zero_grad()
            predicted = model(x[index])
            torch.nn.functional.binary_cross_entropy_with_logits(predicted, y[index][:, None].expand_as(predicted)).backward()
            optimizer.step()
            schedule.step()
        if epoch in epochs:
            model.eval()
            with torch.no_grad():
                result[epoch] = torch.cat([torch.sigmoid(model(part)).mean(1) for part in z.split(8192)]).double().cpu().numpy()
    return result


def main() -> None:
    started, frame = time.time(), rd.load(Path(sys.argv[1]))
    payments = em.Payments(frame[frame.week < em.TEST.start - 1])
    earlier, raw = earlier_fraud(payments), payments.raw()
    strings = [c for c in payments.frame.columns if c in raw and not pd.api.types.is_numeric_dtype(payments.frame[c])]
    history = payments.history().to_numpy(np.float32)
    trees = [10, 20] if QUICK else [300, 500, 800]
    results: list[dict[str, Any]] = []
    for last, weeks in FOLDS:
        train, held = payments.week <= last, np.isin(payments.week, weeks)
        label, evidence = payments.label[train], payments.evidence(last)
        own = [c for c in evidence if c.startswith("client")]
        base = raw.to_numpy(np.float32)
        both = np.hstack([base, evidence.to_numpy(np.float32)])
        tables = {
            "raw": base,
            "own_evidence": np.hstack([base, evidence[own].to_numpy(np.float32)]),
            "link_evidence": np.hstack([base, evidence.drop(columns=own).to_numpy(np.float32)]),
            "all_evidence": both,
            "all_evidence_history": np.hstack([both, history]),
            "mixed_delay": np.hstack([base, mixed_delay_evidence(payments, last, train).to_numpy(np.float32)]),
        }
        fold: dict[str, Any] = {"trainedTo": last}
        kept: dict[str, np.ndarray] = {}

        def note(
            name: str,
            scores: dict[int, np.ndarray],
            fold: dict[str, Any] = fold,
            held: np.ndarray = held,
            kept: dict[str, np.ndarray] = kept,
        ) -> None:
            fold[name] = {str(n): report(payments, held, s, earlier) for n, s in scores.items()}
            kept.update({f"{name}@{n}": s for n, s in scores.items()})
            rd.log(f"to week {fold['trainedTo']} {name}: {json.dumps(fold[name])}")

        for name, table in tables.items():
            note(name, boosted(table[train], label, table[held], trees))
        for name, changes in {
            "depth6": {"max_depth": 6},
            "depth8_slow": {"max_depth": 8, "min_child_weight": 10, "colsample_bytree": 0.25, "reg_lambda": 5.0},
            "depth12_sparse": {"max_depth": 12, "min_child_weight": 5, "colsample_bytree": 0.2, "colsample_bynode": 0.5},
        }.items():
            note(name, boosted(both[train], label, both[held], trees, **changes))
        note("catboost", cat(both[train], label, both[held], [10, 20] if QUICK else [1000, 2000, 3000]))
        categorical = [list(raw.columns).index(c) for c in strings]
        note("tabm", tabm(both[train], label, both[held], categorical, [1, 2] if QUICK else [6, 12]))
        x, c, t = trees[1], (20 if QUICK else 2000), (2 if QUICK else 12)
        blends = {
            "xgb3": [f"depth8_slow@{x}", f"depth12_sparse@{x}", f"mixed_delay@{x}"],
            "xgb_cat": [f"depth12_sparse@{x}", f"catboost@{c}"],
            "xgb_tabm": [f"depth12_sparse@{x}", f"tabm@{t}"],
            "xgb_cat_tabm": [f"depth12_sparse@{x}", f"catboost@{c}", f"tabm@{t}"],
            "all": [f"depth8_slow@{x}", f"depth12_sparse@{x}", f"mixed_delay@{x}", f"catboost@{c}", f"tabm@{t}"],
        }
        for name, members in blends.items():
            note("blend_" + name, {0: 1 / (1 + np.exp(-np.mean([logit(kept[m]) for m in members], axis=0)))})
        results.append(fold)
    mean = {
        f"{name}@{n}": {key: round(float(np.mean([f[name][n][key] for f in results])), 4) for key in results[0][name][n]}
        for name in results[0]
        if name != "trainedTo"
        for n in results[0][name]
    }
    Path(sys.argv[2]).write_text(json.dumps({"folds": results, "mean": mean, "seconds": round(time.time() - started)}, indent=1))
    print("ROUND_TWO_BEGIN")
    for name, value in sorted(mean.items(), key=lambda item: -item[1]["accountPrAuc"]):
        print(f"{name:26}", json.dumps(value))
    print(f"seconds {time.time() - started:.0f}\nROUND_TWO_END")


if __name__ == "__main__":
    main()
