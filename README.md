# TrustGraph Review

[![ci](https://github.com/nilaysrivastava/trustgraph-review-aws/actions/workflows/ci.yml/badge.svg)](https://github.com/nilaysrivastava/trustgraph-review-aws/actions/workflows/ci.yml)

Finds groups of payment accounts that may be working together, explains why, and leaves the decision to a person.

**Status:** complete local application and AWS template, not deployed. The app and its model use synthetic data only. The methods were also
[tested on 590,540 real card payments](benchmarks/ieee_cis/README.md).

![Accounts linked by shared identifiers after one scan](docs/images/scan-network.jpg)

*One scan of 145 fictional accounts. Red: two fraud rings found. Amber: three low-score cases (12 to 14%) that are really honest, for a person to
clear. Green: homes, offices and shops that share things and were left alone.*

## The idea

One account rarely looks suspicious. Six accounts using the same phone number do. But families and offices share things too, so the hard
part is telling them apart.

```mermaid
flowchart TB
    subgraph ring["Likely a ring"]
        A1((Account 1)) --- P[Same phone]
        A2((Account 2)) --- P
        A3((Account 3)) --- P
        A2 --- C[Same card]
        A3 --- C
    end
    subgraph office["Likely an office"]
        B1((Account 4)) --- W[Same Wi-Fi]
        B2((Account 5)) --- W
        B3((Account 6)) --- W
    end
```

Accounts connect *through* what they share, never directly to each other. If 500 accounts share one IP address, that is 500 links instead of
124,750 pairs.

## How it works

```mermaid
flowchart LR
    A[Payments] --> B[Hide<br/>identities]
    B --> C[Link<br/>accounts]
    C --> D[Score]
    D --> E[One case<br/>per ring]
    E --> F[Person<br/>decides]
```

1. **Hide identities.** Phone numbers, cards, emails and other identifiers become keyed tokens before anything is stored.
2. **Link accounts** that share a token, including tokens seen in the last 30 days.
3. **Score** each account with a graph neural network. A second detector looks for sharing that honest accounts almost never show.
4. **Open one case per ring,** with evidence for the analyst.
5. **A person flags or clears it.** The decision goes into the audit trail.

What makes a case trustworthy:

- **Evidence is measured, not guessed:** "Hiding card links lowers the average model score from 95% to 12%" comes from scoring again without those links.
- **The model never decides.** A person gives a reason. Only someone else can overturn it, and both decisions stay on record.

![A case with the model's recommendation, the human decision and the evidence kept apart](docs/images/case.jpg)

## Architecture on AWS

```mermaid
flowchart TB
    U[Analyst] -->|login with role| API[API Gateway + Lambda]
    W[Payment system] -->|signed webhook| API
    API -->|tokenized batch| S3[(S3)]
    API -->|scan record| DB[(DynamoDB)]
    API -->|scan ID only| EB[EventBridge]
    EB --> P
    subgraph SF["Step Functions"]
        P[1 Find linked history] --> M[2 Score in a container] --> O[3 Open cases]
    end
    SF <--> S3
    SF <--> DB
    API -.->|redacted question + evidence| LLM[Bedrock]
```

Only the scan ID travels between steps, so payment data stays in storage and any step can be retried. This is tested against emulated AWS
services, not a real account. [Full design](docs/ARCHITECTURE.md).

## The model

```mermaid
flowchart LR
    F[17 features<br/>per account] --> G[Graph neural<br/>network]
    G --> S[Calibrated<br/>score]
    F --> N[Novelty<br/>detector]
    S --> C[Case for<br/>review]
    N --> C
```

- **Graph neural network:** two relational GraphSAGE layers over seven kinds of link, about 8,000 weights. Trained in PyTorch, served in plain
  numpy.
- **Novelty detector:** learned only from honest accounts, so it can notice a kind of fraud nobody has labelled yet.
- **Popular identifiers count for less,** so a mobile network's IP address does not drown out a shared card.

## Results

**Synthetic test data** (80 separate worlds, 19,885 accounts, 7.6% fraud):

| | |
|---|---:|
| Fraud rings found | 81% |
| Accounts in cases that were fraud | 78% |
| Honest accounts pulled into a case | 1.7% |
| PR-AUC with the graph / without it | 0.81 / 0.29 |

Boosted trees given the same neighbour information score 0.82, a statistical tie. Limits and unseen fraud types: [model card](MODEL_CARD.md).

**Real card payments** (IEEE-CIS, split by time, chance is about 0.03):

| | PR-AUC |
|---|---:|
| Shipped model, not retrained | 0.02 |
| Same graph model, retrained | 0.30 |
| Boosted trees on the dataset's own columns | 0.64 |
| The same columns plus each client's own confirmed fraud | **0.69** |

The last two rows also train on four more weeks; on the same weeks, the trees reach 0.57. So the shipped model is a demonstration, not a
detector for real payments. Links help when a model sees little else and add nothing to the best one, which needs columns the app does not
collect. [All scores, control tests and limits](benchmarks/ieee_cis/README.md).

## Engineering worth a closer look

| Problem | What this does | Proof |
|---|---|---|
| Phone numbers can be guessed from a plain hash | HMAC tokens with a secret key, separate for each field | [`test_domain.py`](backend/tests/test_domain.py) |
| AWS may deliver an event twice | Case IDs come from the scan and its members, so a repeat finds the same case | [`test_workflow.py`](backend/tests/test_workflow.py) |
| Two analysts decide at once | Version check; decision, history, audit event and counters commit in one transaction | [`test_repository_contract.py`](backend/tests/test_repository_contract.py) |
| Tests pass in memory but fail on AWS | One test suite runs against both in-memory and emulated DynamoDB storage | [`test_repository_contract.py`](backend/tests/test_repository_contract.py) |
| A ring splits its payments over several days | New payments are matched with 30 days of identifier history | [`test_api.py`](backend/tests/test_api.py) |
| Training and serving code drift apart | Shared features, and a test that numpy and PyTorch give the same scores | [`test_model.py`](model_pipeline/tests/test_model.py) |
| A chatbot invents facts | Answers must cite stored evidence and use only its numbers, or they are refused | [`test_domain.py`](backend/tests/test_domain.py) |
| A model peeks at the future | Tests that no feature uses a later payment or an unconfirmed label | [`test_benchmark.py`](benchmarks/ieee_cis/test_benchmark.py) |

Python 3.12, Pydantic, strict mypy · PyTorch, numpy, XGBoost · AWS SAM · Next.js, TypeScript · 163 Python, 18 frontend and 17 browser tests

## What changed since the first version

The first version (September 2026) scored 100% on easy made-up data. A review in December found that result meaningless, along with bugs that
would have stopped it on AWS.

| | September 2026 | Now |
|---|---|---|
| Model | Logistic regression on neighbour averages | Two-layer relational GraphSAGE + novelty detector |
| Data | 100 accounts; honest ones shared nothing | 71,851 accounts; families, offices and shops share too |
| Office Wi-Fi shared by 3 people | Wrongly flagged | Not flagged |
| Result | 100%, and so did a simple baseline | 81% of rings at 78% precision, against 4 baselines |
| Real data | None | 590,540 real payments, weaknesses included |
| Python tests | 25 | 163 |

Bugs fixed include payloads too big for Step Functions, retries that opened duplicate cases, and a Lambda package missing its dependencies.
[Why each design choice was made](docs/DECISIONS.md).

## Try it

```bash
make install && make dev    # Python 3.12, Node 22.13+
```

Open http://127.0.0.1:3100, sign in with any email, and scan the bundled batch. The [three-minute demo](docs/DEMO_SCRIPT.md) shows what to
look at.

## Read more

| Page | For |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Data flow, table design, what has and has not been verified |
| [Real-data results](benchmarks/ieee_cis/README.md) | Every score, the control tests, and what they do not show |
| [Decisions](docs/DECISIONS.md) | Why each choice was made, and known limits |
| [Security](SECURITY.md) | Threats, controls, and the test behind each |
| [API](docs/openapi.yaml) | OpenAPI 3.1 |
| [Development](docs/LOCAL_DEVELOPMENT.md) · [Deployment](docs/DEPLOYMENT.md) | Commands |

Built with AI coding tools; see [DISCLOSURE.md](DISCLOSURE.md).
