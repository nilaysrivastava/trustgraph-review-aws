# TrustGraph Review

Finds groups of payment accounts that may be working together, explains why, and leaves the decision to a person.

One account rarely looks suspicious. Six accounts using the same phone number and email do. But families, offices and corner shops
share things too, so the hard part is telling them apart.

**Status:** complete local application and AWS template. The app and its model use synthetic data only. Methods were also
[tested on real card payments](benchmarks/ieee_cis/README.md). Not deployed.

## Try it

```bash
make install && make dev    # Python 3.12, Node 22.13+
```

Open http://127.0.0.1:3100, sign in with any email, and scan the bundled batch. The [three-minute demo](docs/DEMO_SCRIPT.md) shows what to
look at.

## How it works

1. A batch of payments arrives from an analyst or a signed webhook. Identifiers become keyed tokens before anything is stored.
2. Accounts are linked through the tokens they share, including tokens seen in the last 30 days.
3. A graph neural network scores each account. A second detector looks for sharing that no legitimate account shows.
4. Linked suspicious accounts become **one case**, with evidence such as "hiding card links lowers the score from 95% to 12%".
5. A person flags or clears it with a reason. Only someone else can overturn that, and both decisions stay in the audit trail.

## Results on synthetic test data

| | |
|---|---:|
| Fraud rings found | 81% |
| Accounts in cases that were fraud | 78% |
| Honest accounts pulled into a case | 1.7% |
| PR-AUC with the graph / without it | 0.81 / 0.29 |

Boosted trees given the same neighbour information score 0.82, a statistical tie. A repeat on 80 newly
generated worlds (seeds 700000 to 700079) found 84% of rings at 73% precision, with 2.2% of honest accounts pulled in.

Full numbers, fraud types never seen in training, and limits: [model card](MODEL_CARD.md).

## Results on real payments

Tested on 590,540 public card payments (IEEE-CIS), split by time. Chance is about 0.03.

| | PR-AUC |
|---|---:|
| Shipped model, not retrained | 0.02 |
| Same graph model, retrained | 0.30 |
| Boosted trees on the dataset's own columns | 0.64 |
| The same columns plus each client's own confirmed fraud | **0.69** |

The last two rows also train on four more weeks; on the same weeks, the trees reach 0.57.

So the shipped model is a demonstration, not a detector for real payments. Links between accounts help when a model sees little else, and add
nothing to the best one. The best model needs columns the app does not collect, so it is not in the app.
[Full results and limits](benchmarks/ieee_cis/README.md).

## Engineering

- **Backend:** Python 3.12, Pydantic, strict mypy. In-memory and DynamoDB/S3 storage pass the same contract tests.
- **Model:** relational GraphSAGE trained in PyTorch, served in numpy with a parity test.
- **AWS (SAM):** API Gateway, Lambda, Cognito roles, EventBridge with dead letters, Step Functions, DynamoDB transactions, S3, Bedrock.
- **Frontend:** Next.js, TypeScript, runtime schema checks, automated accessibility checks.
- **Reliability:** every step can be retried or delivered twice without duplicate cases.

| Read | For |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Data flow, table design, what has and has not been verified |
| [Real-data results](benchmarks/ieee_cis/README.md) | Every score, the control tests, and what they do not show |
| [Decisions](docs/DECISIONS.md) | Why each choice was made, and known limits |
| [Security](SECURITY.md) | Threats, controls, and the test behind each |
| [API](docs/openapi.yaml) | OpenAPI 3.1 |
| [Development](docs/LOCAL_DEVELOPMENT.md) · [Deployment](docs/DEPLOYMENT.md) | Commands |

Built with AI coding tools; see [DISCLOSURE.md](DISCLOSURE.md).
