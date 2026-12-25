# Results on real payments

The app's own model is trained on synthetic data. This is a separate test on real data: the public
[IEEE-CIS Fraud Detection](https://www.kaggle.com/competitions/ieee-fraud-detection) set, 590,540 card payments, 3.5% fraud.

**In short**

- The shipped model does not transfer to card payments. Without retraining it is no better than chance.
- Retrained, the graph model reaches 0.30 PR-AUC. Boosted trees on the dataset's own columns reach 0.57, or 0.64 when tuned and given four
  more training weeks.
- The best model found reaches **0.695 PR-AUC** (95% range 0.656 to 0.734) by also remembering a client's own confirmed fraud.
- Links between accounts did not improve that model. Shuffled links score the same.

None of this is in the app. It needs columns that the app does not collect.

## How it was tested

- One score per account per week. Chance is about 0.028 PR-AUC.
- Split by time: settings were chosen on weeks 0 to 18, then weeks 20 to 25 were scored (79,096 account-weeks, 2.8% fraud).
- A confirmed fraud counts as known only 30 days after the payment. No label from the test weeks is used, except in the row marked \*.
- Ranges are 95% intervals from resampling cards, so payments on one card stay together.
- Runs used a [public Kaggle notebook](https://www.kaggle.com/code/nilayy21/trustgraph-on-ieee-cis-time-safe-fraud-test)
  on 2026-12-24. Every number here is in [`results/`](results), which holds totals only.

## Test 1: the graph model

Trained on weeks 0 to 14, tuned on 16 to 18.

| Model | PR-AUC | 95% range | Never-seen accounts |
|---|---:|---:|---:|
| Shipped model, not retrained | 0.024 | 0.021–0.030 | 0.032 |
| Rule: shares an identifier | 0.041 | 0.030–0.097 | 0.069 |
| Trees, account's own activity only | 0.177 | 0.142–0.215 | 0.216 |
| Logistic regression, graph features | 0.224 | 0.178–0.274 | 0.269 |
| **GraphSAGE, retrained** | 0.298 | 0.249–0.349 | 0.342 |
| Trees, graph and neighbour features | 0.309 | 0.262–0.357 | 0.352 |
| Trees, all dataset columns | 0.571 | 0.524–0.626 | 0.608 |
| Trees, all dataset columns and graph | 0.569 | 0.522–0.623 | 0.605 |

Does the graph help? It depends on what else the model can see.

| Change | 95% range of the difference | Reading |
|---|---:|---|
| Graph added to own activity | +0.110 to +0.155 | Clear gain |
| Shuffled graph added to own activity | −0.003 to +0.013 | No gain, as expected |
| Graph added to 65 basic columns | +0.008 to +0.041 | Small gain |
| Graph added to all dataset columns | −0.009 to +0.004 | No gain |
| GraphSAGE instead of trees with the same information | −0.024 to +0.001 | Tie |

The data provider's own columns already include counts, such as how many addresses belong to a card. That may be why the graph adds nothing.
The shuffled-graph test on own activity and both tests on basic columns were added after seeing the first results.

## Test 2: an improved model

The average of three XGBoost models, on every dataset column plus the client's own confirmed fraud. Trained on weeks 0 to 18, scored once.

| Model | PR-AUC | 95% range | ROC-AUC | Clients with no earlier fraud | Never-seen accounts |
|---|---:|---:|---:|---:|---:|
| Dataset columns, one XGBoost | 0.637 | 0.594–0.683 | 0.933 | 0.641 | 0.645 |
| Dataset columns, three averaged | 0.628 | 0.582–0.676 | 0.932 | 0.640 | 0.648 |
| **With the client's own confirmed fraud** | **0.695** | 0.656–0.734 | 0.953 | 0.640 | 0.642 |
| With fraud on linked accounts instead | 0.668 | 0.627–0.711 | 0.946 | 0.633 | 0.638 |
| With both | 0.696 | 0.658–0.735 | 0.953 | 0.639 | 0.640 |
| With both, links shuffled | 0.694 | 0.655–0.733 | 0.952 | 0.639 | 0.642 |
| Best model, fraud known after 60 days | 0.676 | 0.632–0.718 | 0.946 | 0.638 | 0.644 |
| Best model, training labels also 30 days late | 0.663 | 0.618–0.705 | 0.938 | 0.630 | 0.632 |
| Best model, labels keep arriving during the test\* | 0.699 | 0.661–0.738 | 0.955 | 0.640 | 0.645 |

| Change | All clients, 95% range | No earlier fraud, 95% range |
|---|---:|---:|
| Best model minus one XGBoost | +0.042 to +0.076 | −0.007 to +0.005 |
| Best model minus the same average without fraud history | +0.049 to +0.087 | −0.006 to +0.005 |
| Links added to the best model | −0.002 to +0.005 | −0.006 to +0.003 |
| Real links minus shuffled links | −0.001 to +0.005 | −0.004 to +0.004 |

At a threshold tuned for 80% precision, the best model flags 2.1% of account-weeks with 77% precision and finds 57% of the fraud. In the
riskiest 1%, 95% are fraud, against 93% for one XGBoost, so the gain is mostly further down the list.

## Tried and dropped

On the tuning weeks, none of these improved the score: spending habits per client, risk scores
passed between linked accounts, CatBoost, and a small [TabM](https://arxiv.org/abs/2410.24210) network. Scores are in
[`results/3_tuning.json`](results/3_tuning.json).

The delayed-fraud idea follows [ATLAS](https://arxiv.org/abs/2509.20339). Nothing here is claimed as a new method.

## Limits

- **The gain is only on clients with an earlier fraud.** For everyone else the best model ties with plain XGBoost.
- **Labels are partly copied.** The organisers also mark later payments as fraud when they share an account, email or billing address with a
  reported one, and 60% of fraud payments follow an earlier fraud on the same account. This flatters any model that remembers past fraud.
- **0.663 is the fairer estimate for live use**, because training labels would arrive late too.
- The test weeks had already scored the models in test 1. They were not used to choose anything in test 2.
- Account ids are not published. Accounts were inferred from card details, billing region and card opening day.
- Only card, device (20% of payments) and network (24%) links exist: no UPI ID, phone, full email or payee. "Card" here means a group of
  similar cards, so part of the graph's gain may be similar cards rather than fraud rings.
- There are no ring labels, so finding rings is still untested on real data.
- Papers on this dataset split it differently, so their scores are not comparable with these.

## Data and code

The dataset is for non-commercial use and may not be passed on, so no payment, account or per-row score is in this repository. Anyone can get
it from Kaggle after accepting the competition rules.

| File | Does |
|---|---|
| `real_data.py` | Test 1: graph model, baselines and shuffled-link control |
| `followup.py` | Test 1: the later control tests |
| `evidence_model.py` | Time-safe features, and the first tuning round |
| `round_two.py` | Second tuning round, with CatBoost and TabM |
| `final_test.py` | Test 2, with frozen settings |
| `notebook.py` | Packs the scripts into one Kaggle notebook |
| `test_benchmark.py` | Checks that no feature sees the future or a label younger than 30 days |

Check the code on made-up rows, from the repository root:

```bash
pip install -r benchmarks/ieee_cis/requirements.txt
python -m pytest benchmarks/ieee_cis
```

Repeat a test on the real data (about 25 minutes on a free Kaggle GPU): run `python benchmarks/ieee_cis/notebook.py final_test.py out.ipynb`,
import the notebook into Kaggle, attach the competition data, and run it.

The scripts are the ones that produced these results. Only formatting, command-line arguments and one loop were tidied afterwards; the features
they compute are identical. The code in this folder is under the [Apache 2.0 licence](LICENSE).
