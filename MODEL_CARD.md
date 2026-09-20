# Structural-risk demonstration model card

## Intended use

This is a small, deterministic, synthetic-only demonstration of structural feature extraction and account-level review prioritization. It is not a production fraud detector, does not make final decisions, and has not been evaluated on real people or real payment activity.

## Data and split

The repository generator creates normal, cycle, fan-out, dense-collusion, and shared-device components using fictional aliases, `.example` email domains, and RFC 5737 documentation IP ranges. Seed `17092026` generated four complete components per pattern. Replicas 0–1 are training data, replica 2 is validation data, and replica 3 is the held-out test data. No test component, edge, account, or label participates in fitting, normalization, or threshold selection.

## Model

Eleven ordered numeric features are defined by `model_pipeline/contracts/feature_schema.v1.json`. A tabular logistic baseline uses account features. The structural model is a carefully tested GraphSAGE-style equivalent: it concatenates each normalized account vector with the mean normalized vector of its projected neighbors, followed by a trained logistic readout. Normalization is fitted on training accounts only. The review threshold is selected once on validation F1. Online inference only loads the saved bundle.

## Newly measured synthetic results

The deterministic training run repeated during the release-candidate audit on 2026-09-18 produced the following controlled synthetic results:

| Split | Complete components | Accounts | Model | Accuracy | Precision | Recall | F1 |
|---|---:|---:|---|---:|---:|---:|---:|
| Validation | 5 | 25 | Tabular baseline | 1.000 | 1.000 | 1.000 | 1.000 |
| Validation | 5 | 25 | Structural | 1.000 | 1.000 | 1.000 | 1.000 |
| Held-out test | 5 | 25 | Tabular baseline | 1.000 | 1.000 | 1.000 | 1.000 |
| Held-out test | 5 | 25 | Structural | 1.000 | 1.000 | 1.000 | 1.000 |

These perfect values reflect deliberately separable toy structures and must not be interpreted as production accuracy, generalization, calibration, or comparative superiority. No target metric was set and the run was not repeated to obtain a preferred result. Machine-readable results and provenance are in `model_pipeline/artifacts/v1/model_card.json`.

## Limitations

- Synthetic topology is far simpler and cleaner than real behavior.
- Labels are generator-defined rather than independently adjudicated.
- The small linear readout has limited representational capacity.
- Amount distributions and identifier sharing are not calibrated to any provider.
- The score is for review prioritization only. An authenticated human records any final decision separately with a reason.
