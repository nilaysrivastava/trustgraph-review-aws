# TrustGraph Review

TrustGraph Review is an original, synthetic-only human-in-the-loop demonstration for investigating structural signals in payment-event networks. It validates and HMAC-tokenizes identifiers, projects shared tokenized identifiers into an account graph, loads a versioned structural-risk artifact, creates evidence-backed review cases, and keeps the model recommendation separate from the authenticated analyst’s decision.

It is not a production fraud detector, payment-provider integration, deployed AWS service, accuracy claim about real people, formal compliance claim, or automatic adverse-action system.

## Eligibility and disclosure

This repository was built from fresh scaffolding and contains no code, data, assets, prose, outputs, metrics, model files, or Git history imported from Abuse-Ring Sentinel or another earlier repository. The event rulebook warning still applies: a project in the same problem space may require written organizer confirmation. None has been provided or claimed. See [DISCLOSURE.md](DISCLOSURE.md).

## What is implemented

- A responsive Next.js analyst interface for authentication, API-backed metrics, scans, graph inspection, case review, bounded chat, human decisions, audit, and architecture.
- A strict Python 3.12 domain/service/repository backend with the routes in [docs/openapi.yaml](docs/openapi.yaml).
- A deterministic generator for normal, cycle, fan-out, dense-collusion, and shared-device components using reserved identifiers only.
- An ordered 11-feature contract, held-out component splits, training-only normalization, validation-only threshold selection, a tabular baseline, and a GraphSAGE-style mean-neighbor structural model.
- A versioned, load-only online bundle and offline/online tensor-parity tests.
- A SAM target architecture containing HTTP API, Cognito, DynamoDB, encrypted S3, EventBridge, Express Step Functions, zip Lambdas, an ARM64 inference image, Bedrock access, retained logs, metrics, and alarms.
- A deterministic local HTTP adapter used by the unmocked Playwright release flow. It uses the real application services with an in-memory repository and a clearly non-production authentication seam.

The local release flow proves application behavior, not AWS runtime behavior. API Gateway authorization, IAM enforcement, EventBridge delivery, Step Functions execution, DynamoDB/S3 semantics, Bedrock access, alarms, latency, and cost remain unexecuted until a controlled deployment.

## Local development

Prerequisites: Node.js 22.13 or newer, Python 3.12, Docker, AWS CLI v2, and AWS SAM CLI.

```bash
python3.12 -m pip install --require-hashes -r backend/requirements-dev.lock
cd frontend && npm ci
```

The application accepts only public browser configuration from `.env.example`; secrets stay in backend configuration. Full setup, local servers, and the test-auth boundary are documented in [docs/LOCAL_DEVELOPMENT.md](docs/LOCAL_DEVELOPMENT.md).

## Verification

```bash
python3.12 -m ruff format --check backend model_pipeline inference scripts
python3.12 -m ruff check backend model_pipeline inference scripts
python3.12 -m mypy
python3.12 -m pytest -q
cd frontend && npm run lint && npm run typecheck && npm test && npm run build && npm run test:e2e
sam validate --lint --template-file infra/template.yaml
cfn-lint infra/template.yaml
./scripts/check-no-secrets.sh
docker build --platform linux/arm64 -f inference/Dockerfile -t trustgraph-inference:rc .
```

The current measured outcomes, exact commands, limitations, and unexecuted AWS-only checks are in [TEST_REPORT.md](TEST_REPORT.md) and [RELEASE_READINESS.md](RELEASE_READINESS.md). Synthetic model results are in [MODEL_CARD.md](MODEL_CARD.md); perfect toy-set scores are explicitly not production accuracy.

## Deployment boundary

No deployment has been performed. [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) lists the explicit inputs and cost-bearing resources for a future controlled deployment. `scripts/stack_outputs.sh` exports only public frontend settings; `scripts/deployed_smoke.sh` verifies a deployed flow; and `scripts/teardown_stack.sh` requires an exact stack name twice before deletion. Retained DynamoDB and S3 data require separate, deliberate cleanup.

Do not commit `.env` files, credentials, local SAM output, browser artifacts, caches, or private keys.
