"""Follow-up decided AFTER seeing the first results: is the graph gain caused by real links, or by who has an identifier?

python followup.py DATA_DIR OUT.json [--quick]
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import real_data as rd

from model_pipeline.evaluate import average_precision
from model_pipeline.features import FEATURES, OWN_FEATURES
from model_pipeline.train import neighbour_rows

quick = "--quick" in sys.argv
rounds, draws = (20, 20) if quick else (400, 300)
frame = rd.load(Path(sys.argv[1]))
splits = {name: rd.graph_split(frame, weeks) for name, weeks in rd.WEEKS.items()}
shuffled = rd.shuffled_links(frame)
control = {name: rd.graph_split(shuffled, weeks) for name, weeks in rd.WEEKS.items()}
del shuffled
engineered = [c for c in frame.columns if c[0] in "CDV" and c[1:].isdigit()]
table = rd.raw_table(frame.drop(columns=engineered))
rd.log(f"basic columns: {table.shape[1]}, dropped provider-computed columns: {len(engineered)}")
train, test = splits["train"], splits["test"]
mean, std = train.rows.mean(axis=0), train.rows.std(axis=0)
std[std == 0] = 1.0
own = [FEATURES.index(name) for name in OWN_FEATURES]


def inputs(name: str) -> dict[str, np.ndarray]:
    basic = rd.raw_rows(table, splits[name])
    real, fake = (neighbour_rows(s[name], (s[name].rows - mean) / std) for s in (splits, control))
    return {
        "own_activity": splits[name].rows[:, own],
        "own_plus_graph": real,
        "own_plus_shuffled_graph": fake,
        "basic_columns": basic,
        "basic_plus_graph": np.hstack([basic, real]),
        "basic_plus_shuffled_graph": np.hstack([basic, fake]),
    }


fit, held = inputs("train"), inputs("test")
seen = set(frame.account[frame.week < rd.WEEKS["test"].start])
fresh = np.array([account not in seen for account in test.group])
card = pd.factorize(pd.Series(test.group).str.split("|").str[0])[0]
draw = np.random.default_rng(1).poisson(1.0, (draws, card.max() + 1))[:, card]
results, samples = {}, {}
for name in fit:
    scores = rd.trees(fit[name], train.labels, rounds).predict_proba(held[name])[:, 1]
    samples[name] = rd.weighted_ap(test.labels, scores, draw)
    samples[name + ":new"] = rd.weighted_ap(test.labels[fresh], scores[fresh], draw[:, fresh])
    results[name] = {
        "prAuc": round(average_precision(test.labels, scores), 4),
        "prAuc95": rd.interval(samples[name]),
        "prAucNewAccounts": round(average_precision(test.labels[fresh], scores[fresh]), 4),
    }
    rd.log(f"{name}: {results[name]}")
pairs = [
    ("own_plus_graph", "own_activity"),
    ("own_plus_shuffled_graph", "own_activity"),
    ("own_plus_graph", "own_plus_shuffled_graph"),
    ("basic_plus_graph", "basic_columns"),
    ("basic_plus_shuffled_graph", "basic_columns"),
    ("basic_plus_graph", "basic_plus_shuffled_graph"),
]
paired = {f"{a} - {b}{suffix}": rd.interval(samples[a + suffix] - samples[b + suffix]) for a, b in pairs for suffix in ("", ":new")}
Path(sys.argv[2]).write_text(json.dumps({"results": results, "paired95": paired}, indent=1))
print("FOLLOWUP_BEGIN\n" + json.dumps({"results": results, "paired95": paired}, indent=1) + "\nFOLLOWUP_END")
