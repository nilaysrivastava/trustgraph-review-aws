"""On made-up rows: no feature may depend on anything after the payment, or on a label younger than the delay."""

import evidence_model as em
import numpy as np
import pandas as pd
import pytest
import real_data as rd
from fake_data import write
from sklearn.metrics import average_precision_score


@pytest.fixture(scope="module")
def frame(tmp_path_factory: pytest.TempPathFactory) -> pd.DataFrame:
    return rd.load(write(tmp_path_factory.mktemp("made-up")))


def same(left, right, rows):
    a, b = left.to_numpy()[rows], right.to_numpy()[rows]
    assert np.array_equal(np.isnan(a), np.isnan(b))
    np.testing.assert_allclose(np.nan_to_num(a), np.nan_to_num(b), rtol=1e-4, atol=1e-3)


def test_future_payments_do_not_change_past_features(frame):
    cut = 90 * em.DAY
    full, past = em.Payments(frame), em.Payments(frame[frame.TransactionDT < cut])
    rows = np.flatnonzero(full.seconds < cut)
    risk = np.random.default_rng(0).random(len(full.seconds))
    for a, b in ((full.history(), past.history()), (full.evidence(99), past.evidence(99)), (full.spread(risk), past.spread(risk[rows]))):
        assert list(a) == list(b)
        same(a, b.reindex(range(len(a))), rows)


def test_young_and_unreleased_labels_are_invisible(frame):
    payments = em.Payments(frame)
    before = payments.evidence(12)
    now = 100 * em.DAY
    young = (payments.seconds > now - em.DELAY) | (payments.week > 12)
    payments.label = np.where(young, 1 - payments.label, payments.label)
    after = payments.evidence(12)
    same(before, after, np.flatnonzero(payments.seconds < now))
    assert not np.allclose(np.nan_to_num(before.to_numpy()[-500:]), np.nan_to_num(after.to_numpy()[-500:]))


def test_sums_match_a_slow_direct_count(frame):
    payments = em.Payments(frame)
    evidence, history = payments.evidence(99), payments.history()
    line, client = payments.lines["device"], payments.lines["client"].codes
    rows = [i for i in np.random.default_rng(1).choice(len(payments.label), 4000, replace=False) if line.codes[i] >= 0][:300]
    for i in rows:
        mine = np.arange(len(line.codes)) < i
        shared = mine & (line.codes == line.codes[i])
        old = shared & (payments.seconds <= payments.seconds[i] - em.DELAY)
        assert evidence.device_fraud[i] == payments.label[old].sum()
        assert evidence.device_others_fraud[i] == payments.label[old & (client != client[i])].sum()
        assert history.device_seen[i] == shared.sum()
        assert history.device_clients[i] == len(set(client[shared]))
        assert history.device_week[i] == (shared & (payments.seconds >= payments.seconds[i] - 7 * em.DAY)).sum()


def test_first_stage_never_trains_on_the_block_it_scores(frame, monkeypatch):
    payments, seen = em.Payments(frame), []
    monkeypatch.setattr(em, "fit", lambda rows, labels, rounds: rows[:, 0].max())
    monkeypatch.setattr(em, "score", lambda newest, rows: seen.append((newest, rows[:, 0].min())) or np.zeros(len(rows)))
    em.forward_risk(payments.week[:, None].astype(float), payments, 14, 1, {})
    assert len(seen) == 5 and all(newest < oldest for newest, oldest in seen)


def test_weighted_average_precision_matches_scikit_learn():
    rng = np.random.default_rng(3)
    labels, scores = rng.integers(0, 2, 500), rng.random(500).round(2)  # rounded, so that scores tie
    weights = rng.poisson(1.0, (5, 500))
    expected = [average_precision_score(labels, scores, sample_weight=weight) for weight in weights]
    np.testing.assert_allclose(rd.weighted_ap(labels, scores, weights), expected)
