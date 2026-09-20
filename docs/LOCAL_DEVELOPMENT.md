# Local development

## Prerequisites

Python 3.12, Node 22, Docker with ARM64 build support, AWS CLI v2, SAM CLI, and `jq` for deployment scripts.

## Install

```bash
python3.12 -m pip install --require-hashes -r backend/requirements-dev.lock
cd frontend && npm ci
```

Copy `.env.example` to an ignored local environment file only when running against configured AWS resources. Never put secrets in `NEXT_PUBLIC_*` variables.

## Deterministic local browser flow

Playwright starts two local processes: `scripts/local_api.py` on port 3001 and Next.js on port 3100. The API uses the real Pydantic handlers, tokenization, graph builder, saved model bundle, evidence/case services, and an in-memory repository. The non-production authentication seam returns a fixed test access token. Critical release-flow tests do not intercept API responses.

```bash
cd frontend
npx playwright test e2e/release-flow.spec.ts
```

This proves local application behavior only. It does not emulate AWS IAM, Cognito cryptographic JWT verification, API Gateway, S3, DynamoDB, EventBridge, Step Functions, Bedrock, or CloudWatch.

## Full local checks

Use `make check`, then run the commands listed in `TEST_REPORT.md`, including dependency/secret scans, Playwright, Docker, `cfn-lint`, and `sam validate --lint`.
