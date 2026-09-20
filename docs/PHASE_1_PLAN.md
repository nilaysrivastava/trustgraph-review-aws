# Phase 1 implementation plan

This plan records the implementation boundary before Phase 1 code changes. The repository is fresh scaffolding; no material from Abuse-Ring Sentinel or any earlier repository will be imported. The eligibility warning in `README.md` and the uncompleted organizer-approval disclosure in `DISCLOSURE.md` remain authoritative.

## Baseline audit (2026-09-17)

- Inspected every starter file, including all documentation, the frontend shell, backend health handler, sample data, lockfile metadata, scripts, and SAM template.
- Toolchain: Node `v22.19.0`; default `python3` `3.9.0`; explicit `python3.12` `3.12.4`; Docker `29.4.3`; AWS CLI `2.35.2`; SAM CLI `1.163.0`; Git `2.45.0`.
- The untouched unit test fails under the default Python because `datetime.UTC` requires Python 3.11+. Tests will use `python3.12`.
- Basic `sam validate` reports the starter template valid. SAM could not write optional telemetry metadata outside the workspace, but returned exit status 0.
- There is no Git repository, consistent with the phase instructions.

## Requirement map

| Requirement | Implementation files | Verification | AWS resources |
|---|---|---|---|
| Deterministic synthetic normal/cycle/fan-out/dense/shared-device data using reserved identifiers | `model_pipeline/synthetic.py`, `sample-data/synthetic-payments.json` | `model_pipeline/tests/test_pipeline.py` | None (offline build) |
| HMAC-tokenized account projection | `backend/domain/security.py`, `model_pipeline/projection.py` | projection and redaction tests | Secrets Manager secret reference |
| One ordered versioned feature contract and offline/online parity | `model_pipeline/contracts/feature_schema.v1.json`, `model_pipeline/features.py`, `model_pipeline/online.py` | fixture parity test | Bundle packaged in the inference image |
| Tabular baseline and GraphSAGE-style structural model | `model_pipeline/model.py`, `model_pipeline/train.py` | deterministic model/evaluation tests | ECR image, inference Lambda |
| Component-level train/validation/test isolation; train-only normalization and validation-only threshold | `model_pipeline/split.py`, `model_pipeline/train.py` | split-isolation and fit-provenance assertions | None |
| Versioned load-only bundle | `model_pipeline/bundle.py`, `model_pipeline/artifacts/v1/*`, `MODEL_CARD.md` | bundle loading and no-online-training tests | Bundle packaged in the inference image |
| Strict API and persistence models | `backend/domain/models.py` | request/contract tests | API Gateway, DynamoDB |
| Domain/service/repository separation | `backend/domain/*`, `backend/services/*`, `backend/repositories/*` | unit and integration tests with in-memory repositories | DynamoDB and S3 implementations |
| Error envelope, request IDs, structured redacted logs, bounds | `backend/shared/http.py`, `backend/shared/logging.py`, `backend/functions/api/app.py` | malformed/oversized/redaction tests | API Gateway/Lambda logs |
| Cognito identity | `backend/domain/auth.py` | identity and protected-handler tests | Cognito user pool/client, HTTP API JWT authorizer |
| HMAC webhook, timestamp/replay/idempotency TTL | `backend/services/webhooks.py`, repositories | signature/replay/duplicate tests | Secrets Manager, DynamoDB TTL |
| Tokenize before persistence/evidence/chat | `backend/domain/security.py`, scan/webhook services | tokenization and boundary tests | Secrets Manager, S3, DynamoDB, Bedrock |
| Sanitized payload storage and single-table access patterns | `backend/repositories/aws.py`, `backend/repositories/memory.py` | repository contract tests | private S3 bucket, DynamoDB with two GSIs |
| Cursor pagination without request-path scans | repositories and case/audit services | pagination/filter tests and template assertions | DynamoDB GSIs |
| Application-preserved recommendations and separate decisions with conflict protection | `backend/services/cases.py` | conflict and preservation tests | DynamoDB conditional writes |
| Precedent similarity with provenance | `backend/services/precedents.py` | precedent provenance tests | stored DynamoDB embeddings |
| Stored-record operational metrics | `backend/services/metrics.py` | metric aggregation tests | DynamoDB GSI queries |
| Scan workflow and safe failure persistence | `backend/services/scans.py`, `backend/functions/workflow/app.py`, `infra/template.yaml` | valid/empty/failure/end-to-end tests | EventBridge, Step Functions Express, Lambdas |
| Safe graph API output | scan result models/services | response contract tests | API Gateway |
| Evidence-bounded Bedrock Converse chat and deterministic fallback | `backend/services/chat.py`, Bedrock adapter | supported/unsupported/timeout tests | Bedrock Runtime |
| Complete serverless infrastructure, permissions, retention, alarms, outputs | `infra/template.yaml`, `inference/Dockerfile` | `backend/tests/test_infra.py`, Docker build, `sam validate --lint` | HTTP API, Cognito, DynamoDB, S3, EventBridge, Step Functions, ECR/image Lambda parameter, logs, alarms, Secrets Manager reference |
| Local deterministic end-to-end flow | `backend/tests/test_integration.py` | pytest integration scenario | in-memory test doubles only |

## Implementation and validation sequence

1. Add the deterministic model/data modules and contracts, train with fixed seeds, then record the measured synthetic result and limitations without target-driven tuning. Deterministic release audits may reproduce the same run.
2. Add strict domain models, security boundaries, in-memory and AWS repositories, services, and thin Lambda adapters.
3. Add workflow handlers and infrastructure resources with explicit routes and least-privilege policies.
4. Add unit, contract, integration, and infrastructure assertions.
5. Run formatter, Ruff, mypy, all Python tests, deterministic training/evaluation, Docker image build, SAM lint validation, secret scan, and a local end-to-end flow. Record failures honestly when a local prerequisite is unavailable.

## Explicit boundaries

- Phase 1 does not build the full frontend, deploy resources, initialize Git, create a remote, or commit.
- All evaluation data is newly generated and synthetic. Reserved `.example` domains and RFC 5737 documentation IP ranges are used.
- Recommendations are model outputs; only an authenticated reviewer can create a separate final decision event.
- The model is a small demonstration, not a production fraud detector or a claim of performance on real data.
