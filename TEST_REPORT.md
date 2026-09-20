# Release-candidate test report

Audit date: 2026-09-18. Environment: macOS arm64, Node 22.19.0, npm 10.9.3, Python 3.12.4, Docker 29.4.3, AWS CLI 2.35.2, SAM CLI 1.163.0, Git 2.45.0. No AWS deployment was performed.

## Results

| Area | Exact command | Exit | Result |
|---|---|---:|---|
| Reproducible Python install | `python3.12 -m pip install --require-hashes -r backend/requirements-dev.lock` | 0 | Exact hash-locked environment installed |
| Python format | `python3.12 -m ruff format --check backend model_pipeline inference scripts` | 0 | 46 files formatted |
| Python lint | `python3.12 -m ruff check backend model_pipeline inference scripts` | 0 | No findings |
| Type checking | `python3.12 -m mypy` | 0 | No issues in 40 source files |
| Backend/model/contract/infrastructure tests | `python3.12 -m pytest -q` | 0 | 25 passed in 0.11s |
| Deterministic model reproduction | `python3.12 -m model_pipeline.train --output model_pipeline/artifacts/v1` | 0 | Seed 17092026; bundle reproduced |
| Reproducible frontend install | `npm ci` in `frontend/` | 0 | 569 packages installed; 0 vulnerabilities reported |
| Frontend lint | `npm run lint` in `frontend/` | 0 | No findings |
| Frontend type check | `npm run typecheck` in `frontend/` | 0 | No findings |
| Frontend unit/component tests | `npm test` in `frontend/` | 0 | 6 passed across 2 files |
| Production frontend build | `npm run build` in `frontend/` | 0 | 9 routes built; 8 static and 1 dynamic |
| Browser suite | `npm run test:e2e` in `frontend/` | 0 | 15 passed in 15.9s |
| Dedicated accessibility suite | `npm run test:a11y` in `frontend/` | 0 | 3 passed in 6.7s |
| Shell syntax | `bash -n scripts/check-no-secrets.sh scripts/stack_outputs.sh scripts/deployed_smoke.sh scripts/teardown_stack.sh` | 0 | Valid |
| Repository secret patterns | `./scripts/check-no-secrets.sh` | 0 | No basic secret patterns or unexpected environment files |
| Gitleaks | `rg --files -0 -g '!**/node_modules/**' -g '!**/.next/**' -g '!**/test-results/**' -g '!**/playwright-report/**' -g '!**/__pycache__/**' -g '!*.pyc' -g '!*.tsbuildinfo' \| xargs -0 cat \| DOCKER_CONFIG=/private/tmp/trustgraph-docker-config docker run --rm -i zricethezav/gitleaks:v8.24.2 stdin --no-banner --redact` | 0 | About 742 KB scanned; no leaks found |
| npm advisory audit | `npm audit --audit-level=high` in `frontend/` | 0 | 0 vulnerabilities |
| Python advisory audit | `python3.12 -m pip_audit --cache-dir /private/tmp/trustgraph-pip-audit -r backend/requirements.lock` | 0 | No known vulnerabilities |
| CloudFormation lint | `cfn-lint infra/template.yaml` | 0 | No findings |
| SAM lint validation | `sam validate --lint --template-file infra/template.yaml` | 0 | Valid SAM template |
| ARM64 inference build | `DOCKER_CONFIG=/private/tmp/trustgraph-docker-config docker build --platform linux/arm64 -f inference/Dockerfile -t trustgraph-inference:rc .` | 0 | Digest-pinned base; image built |
| Image metadata | `docker image inspect trustgraph-inference:rc --format '{{.Architecture}} {{.Os}} {{.Config.Cmd}}'` | 0 | `arm64 linux [inference.app.handler]` |
| Image inference smoke | `docker run --platform linux/arm64 --rm --entrypoint python trustgraph-inference:rc -c 'from inference.app import handler; e=[{"accountToken":"a","deviceToken":"d","amountPaise":100},{"accountToken":"b","deviceToken":"d","amountPaise":200}]; r=handler({"events":e},None); assert r["modelVersion"]=="structural-risk-v1" and len(r["predictions"])==2; print(r["modelVersion"],len(r["predictions"]))'` | 0 | `structural-risk-v1`, 2 predictions |

An intermediate Ruff run found one import-order issue after a new regression test; `ruff --fix` corrected it and the complete Python gate was rerun successfully. Docker Desktop's credential helper initially stalled public pulls; the final builds used an isolated empty Docker credential configuration and succeeded. No failure was suppressed.

## End-to-end proof

`frontend/e2e/release-flow.spec.ts` contains no request interception. It starts the real local HTTP adapter and proves: test authentication and restoration; bundled fixture submission; backend validation and HMAC tokenization; reviewer-scoped scan idempotency; real queued → running → succeeded polling; canonical 11-feature construction; saved-bundle inference with training patched to fail if called; persisted evidence and cases; API-produced graph and statuses; queue/detail retrieval; supported and unsupported chat behavior; reasoned human decision persistence; recommendation preservation; distinct recommendation/decision audit records; and browser-refresh persistence.

Other Playwright tests deliberately intercept routes to exercise loading, malformed schema, network/error, polling transition, conflict, and other difficult UI states. Those auxiliary mocks are not the release-path proof.

## Accessibility findings

Axe reported no automatically detectable violations on the tested core routes. Keyboard focus, skip/navigation behavior, reduced-motion CSS, mobile navigation, accessible graph table fallback, and horizontal overflow at 360, 768, 1280, and 1440 pixel viewports passed. Automated checks do not replace screen-reader and human visual review on a deployed origin.

## Newly measured synthetic results

The release audit repeated the single deterministic configuration without tuning. Validation and held-out test each contain five complete components and 25 accounts. Both the tabular baseline and structural model measured accuracy, precision, recall, and F1 of 1.000 on both splits. These perfect values are a property of deliberately separable toy data, not production accuracy or evidence of real-world generalization.

## Not executed

No AWS stack was built with `sam build --use-container`, packaged, deployed, or smoke-tested. Consequently, live Cognito rejection, IAM evaluation, EventBridge delivery, Express workflow execution, DynamoDB/S3 behavior, Bedrock Converse, CloudWatch logs/alarms, Amplify hosting, latency, and cost remain unverified. The deployed smoke and teardown scripts were syntax-checked but not called.
