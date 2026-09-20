# Four Codex prompts

Use these prompts in order. Give Codex one prompt, review its changes and test output, then continue. Do not combine the four phases.

## Prompt 1 — Build the fresh AWS backend and model pipeline

```text
Read README.md, DISCLOSURE.md, every file under docs/, the current frontend shell, backend health handler, sample data, and infra/template.yaml before editing.

This is a genuinely fresh repository. Do not import, copy, download, reconstruct, or paste code, datasets, model files, generated outputs, prose, HTML, images, metrics, or Git history from Abuse-Ring Sentinel or any earlier repository. You may implement the high-level product specification from scratch. Keep DISCLOSURE.md truthful and do not claim organizer approval unless I provide it.

Work only on the backend, model pipeline, infrastructure, and their tests in this phase. Do not build the full frontend yet.

FIRST: AUDIT AND PLAN

1. Inspect the entire starter.
2. Check installed Node, Python, Docker, AWS CLI, SAM CLI, and Git versions.
3. Run the existing backend tests and SAM validation.
4. Write docs/PHASE_1_PLAN.md mapping every requirement to files, tests, and AWS resources.
5. Do not delete existing truth/eligibility warnings.

IMPLEMENT A NEW MODEL PIPELINE

Implement new code for a small, deterministic structural-risk demonstration using only synthetic data created in this repository.

1. Create a synthetic generator for normal accounts plus cycle, fan-out, dense collusion, and shared-device patterns.
2. Use reserved example domains/IP ranges and never use real personal data.
3. Convert event identifiers into an account-to-account projection using shared tokenized identifiers.
4. Define one ordered numeric feature schema in a versioned JSON contract.
5. Implement a tabular baseline and GraphSAGE-style structural model using PyTorch/PyTorch Geometric or a carefully tested equivalent.
6. Split by complete held-out synthetic components/rings so test-ring edges and labels do not participate in training.
7. Fit normalization and threshold selection only on training/validation data, never the test set.
8. Set deterministic seeds.
9. Keep the evaluation honest; do not invent target metrics or tune until a preferred result appears.
10. Save a versioned model bundle containing:
    - model_state.pt
    - feature_schema.json
    - normalization.json
    - thresholds.json
    - model_card.json
11. Implement a separate online inference module that loads the bundle and never trains.
12. Add a fixture-based parity test proving offline and online feature builders produce identical ordered tensors.
13. Add tests proving online inference never calls training and held-out labels/edges are excluded.
14. Record newly measured results and limitations in MODEL_CARD.md, explicitly labelled synthetic.

IMPLEMENT THE BACKEND

Use Python 3.12 with clear domain/service/repository separation. Use strict Pydantic models at request and persistence boundaries.

Implement these endpoints:

- GET /health
- POST /v1/scans
- GET /v1/scans/{scanId}
- POST /v1/webhooks/razorpay
- GET /v1/cases
- GET /v1/cases/{caseId}
- POST /v1/cases/{caseId}/decision
- POST /v1/cases/{caseId}/chat
- GET /v1/audit
- GET /v1/metrics

Implement:

- Consistent errors with code, message, requestId, and optional details.
- Request/correlation IDs in structured logs.
- Request body and pagination limits.
- Cognito reviewer identity extraction.
- Constant-time webhook HMAC verification.
- Timestamp/replay protection.
- Idempotency records with TTL.
- HMAC tokenization before identifiers reach logs, S3, DynamoDB, model evidence, or Bedrock.
- Sanitized S3 payload storage.
- DynamoDB single-table access patterns from docs/DATA_CONTRACT.md.
- Cursor pagination without table scans in request handlers.
- Separate immutable-in-application recommendation and human-decision event items.
- Mandatory human decision reason and reviewer identity.
- Conditional writes preventing silent concurrent overwrites.
- Precedent retrieval from resolved cases using stored embeddings and cosine similarity, with provenance and no automatic decision.
- Operational metrics computed from stored records, not hard-coded.

IMPLEMENT THE SCAN WORKFLOW

Use EventBridge and Step Functions Express:

validate -> sanitize/tokenize -> persist input -> project graph -> build features -> invoke versioned inference -> extract deterministic evidence -> create cases -> finalize scan

Persist failure status and a safe error message if any state fails. Return nodes, edges, scores, patterns, evidence IDs, and status from the scan API. Do not return direct identifiers.

IMPLEMENT BEDROCK CHAT

Use Amazon Bedrock Runtime Converse API with BEDROCK_MODEL_ID from configuration.

- Build prompts only from bounded stored evidence for the requested case.
- Never send raw events, secrets, emails, phone numbers, full IP addresses, device IDs, card fingerprints, or unrelated cases.
- Require structured answers with evidence IDs.
- Explicitly answer that evidence is unavailable when the case does not support a claim.
- Add input/output limits, timeout handling, safe errors, and a deterministic fallback narrative.
- The model may explain evidence but must never produce the final risk decision.

COMPLETE AWS SAM INFRASTRUCTURE

Extend infra/template.yaml with:

- API Gateway HTTP API.
- Cognito User Pool/client and JWT authorizer.
- DynamoDB table with both GSIs, encryption, PITR, and TTL.
- Private encrypted/versioned S3 bucket.
- EventBridge bus/rules.
- Step Functions Express workflow with logging.
- Zip Lambdas for lightweight handlers.
- ECR/Lambda container arrangement for heavy inference.
- Explicit CloudWatch log retention, metrics, and alarms.
- Webhook-secret reference in Secrets Manager or SSM, not plaintext.
- Least-privilege IAM with no blanket permissions.
- Parameters for stage, allowed origin, Bedrock model ID, and secret reference.
- Outputs required by Amplify.

Keep the public health route unauthenticated, analyst routes Cognito-protected, and webhook route HMAC-protected. Restrict CORS through a parameter.

TESTS

Add unit, contract, and integration tests covering at minimum:

- Synthetic generator determinism.
- Held-out-component split isolation.
- Feature parity.
- Model bundle loading.
- No online training.
- Valid scan.
- Empty/no-pattern scan.
- Malformed and oversized payloads.
- Signature failure.
- Replay and duplicate webhook.
- Tokenization and log redaction.
- Partial workflow failure.
- Case pagination/filtering.
- Simultaneous/conflicting decisions.
- Recommendation preservation after override.
- Precedent provenance.
- Supported/unsupported Bedrock questions.
- Bedrock timeout and deterministic fallback.
- IAM/SAM template assertions.

VALIDATE

Run formatting, Ruff, mypy, backend unit/integration tests, model tests, Docker inference-image build, `sam validate --lint`, and a local end-to-end backend flow with test doubles/local services. Fix failures rather than suppressing them.

Do not deploy, initialize Git, create a remote repository, or commit in this phase.

Finish with:

- Files created/changed.
- Architecture implemented.
- Exact commands and results.
- Actual newly measured synthetic results.
- Security checks.
- Known limitations.
- Anything that could not be verified locally.
```

## Prompt 2 — Build and connect the complete frontend

```text
Read the complete repository and the Phase 1 report. Run the backend tests and inspect the real OpenAPI/API schemas before editing. If backend contracts and docs disagree, correct the contract deliberately and update tests/docs together.

Work on the Next.js frontend and frontend-facing integration in this phase. Do not deploy or create a Git repository yet.

DESIGN

Build an original, polished analyst product. The desired visual direction is:

- Near-black/navy foundation.
- Restrained cyan/violet risk accents.
- Large editorial typography.
- Subtle grid and network atmosphere.
- Translucent navigation and layered panels.
- High information density on investigation screens without clutter.
- Deliberate motion with reduced-motion support.

Do not copy old project HTML, the supplied reference ZIP’s source/assets/copy, external Vercel media, fake logos, fake testimonials, pricing, or fake metrics. Use only original CSS/components and properly licensed dependencies. Record all dependencies/assets in ATTRIBUTIONS.md.

IMPLEMENT ROUTES

1. `/`
   - Clear problem and user.
   - Three-step working flow.
   - Honest AWS architecture summary.
   - Clearly labelled synthetic demonstration boundary.
   - Sign in and try-demo calls to action.

2. `/login`
   - Cognito sign-in, sign-out, password-reset flow where supported, session restoration, token expiry handling, and accessible errors.

3. `/dashboard`
   - GET /v1/metrics.
   - Recent scans and cases.
   - Queue distribution and latest status.
   - No hard-coded operational values.

4. `/scan`
   - Choose the bundled synthetic fixture or upload JSON.
   - Validate/preview input before submission.
   - POST /v1/scans.
   - Poll GET /v1/scans/{scanId} with bounded backoff and cleanup.
   - Show real workflow stages and failure state.
   - Render returned graph nodes/edges using an accessible visualization library or original SVG/canvas implementation.
   - Distinguish normal/review/high-risk states.
   - Node selection shows server-returned score and evidence.
   - Never compute or fabricate risk client-side.

5. `/cases`
   - Server-side/cursor pagination.
   - Filters for status, score band, pattern, and date.
   - Search where supported by the API.
   - URL-persisted filter state.

6. `/cases/[caseId]`
   - Recommendation, score, model version, and status.
   - Graph neighborhood.
   - Evidence claims with evidence IDs and sources.
   - Similar resolved precedents with provenance.
   - Bedrock evidence-bounded chat.
   - Suggested questions that still call the real API.
   - Human flag/clear decision form with mandatory reason.
   - Confirmation dialog.
   - POST decision, refetch, and show separate recommendation/decision timelines.
   - Disable impossible duplicate actions based on server state, but rely on the server for concurrency enforcement.

7. `/audit`
   - Paginated event timeline.
   - Filters by case, actor, event type, and date.
   - Clear difference between model recommendation and human decision.

8. `/architecture`
   - Compact accurate AWS diagram.
   - Service responsibilities.
   - Serverless/cost rationale.
   - Privacy flow and limitations.

FRONTEND ENGINEERING

- Configure AWS Amplify Auth for the Cognito outputs.
- Use one typed API client.
- Obtain supported Cognito access/ID tokens through Amplify APIs.
- Attach tokens only to protected requests.
- Use Zod to validate all responses.
- Model loading, empty, success, validation, unauthorized, forbidden, conflict, rate-limit, network, retry, and server-error states.
- Use an error boundary and not-found pages.
- Abort obsolete polling/fetches.
- Prevent duplicate submissions.
- Keep secrets out of NEXT_PUBLIC variables.
- Use environment validation with clear startup errors.
- Add semantic landmarks, form labels, keyboard support, visible focus, screen-reader text, accessible graph fallback/table, and contrast-safe colors.
- Support 360, 768, 1280, and 1440 pixel layouts.
- Use skeletons without causing layout shift.
- Avoid unnecessary heavy animation and three-dimensional effects.

TRUTHFUL CONTENT

- Every operational metric comes from an API.
- Every scan status comes from the backend.
- Every node, edge, score, pattern, and evidence item comes from the backend.
- Every chat response comes from the case-chat endpoint.
- Clearly label synthetic evaluation results and deployed demo behavior separately.
- Never claim production accuracy, automatic fraud classification, a payment-provider partnership, formal RBI compliance, or absolute ledger immutability.

TESTING

Add unit/component tests and Playwright end-to-end tests for:

- Session restoration and protected-route redirect.
- Dashboard loading/empty/error/success.
- Valid and invalid scan upload.
- Scan creation and real polling transitions.
- Workflow failure.
- Graph rendering from server data.
- Accessible graph alternative.
- Case filters and cursor pagination.
- Case detail/evidence/precedents.
- Supported chat question.
- Evidence-unavailable answer.
- Human decision validation, confirmation, success, and conflict.
- Recommendation remaining unchanged.
- Audit filters and pagination.
- Keyboard-only navigation.
- Mobile navigation.
- Reduced-motion behavior.
- API schema mismatch handling.

Run npm install, lint, typecheck, tests, Playwright tests against deterministic backend fixtures, production build, and an accessibility scan. Fix every failure rather than bypassing rules.

Remove the starter placeholder pages only after their complete replacements work.

Do not deploy, initialize Git, create a remote, or commit yet.

Finish with:

- Route-by-route implementation summary.
- API endpoint used by every dynamic screen.
- Test commands and results.
- Accessibility findings.
- Bundle/build notes.
- Remaining placeholders or blockers.
```

## Prompt 3 — Prove the complete system and prepare deployment

```text
Treat this as a release-candidate audit. Read every source, infrastructure, test, and documentation file. Do not trust earlier summaries; verify behavior from code and tests.

Do not deploy, initialize Git, create a remote, or commit yet.

END-TO-END PROOF

Create a deterministic local/test environment and prove this complete flow:

1. Analyst authentication test seam succeeds.
2. Frontend submits the bundled synthetic batch.
3. Backend validates and tokenizes identifiers.
4. Idempotent scan record is created.
5. Workflow builds the account graph and canonical feature tensor.
6. Inference loads the saved artifact and does not train.
7. Cases and deterministic evidence are persisted.
8. Frontend receives real workflow state and graph data.
9. Case queue and case detail load from APIs.
10. A supported chat question returns evidence IDs.
11. An unsupported question admits insufficient evidence.
12. A human decision with a reason is persisted.
13. The model recommendation is unchanged.
14. Audit view shows separate records.
15. Browser refresh preserves state.

Add or repair contract, integration, and Playwright tests until this succeeds without hard-coded frontend results.

SECURITY AND PRIVACY AUDIT

- Scan tracked files for credentials, secrets, private keys, raw PII, and accidental environment files.
- Verify logs never contain raw input payloads or direct identifiers.
- Verify S3 public access block and encryption.
- Verify DynamoDB encryption, PITR, TTL only for disposable records, and conditional event writes.
- Verify Cognito protection for analyst endpoints.
- Verify HMAC, replay, and idempotency controls for webhook ingestion.
- Verify strict CORS parameterization.
- Verify least-privilege IAM; explain any wildcard resource required by AWS semantics.
- Verify Bedrock receives bounded tokenized evidence only.
- Verify explicit log retention and alarms.
- Add dependency, secret, and CloudFormation/SAM scanning to a CI workflow.

TRUTH AUDIT

Compare all README/UI/model-card/demo/architecture claims with implemented and tested behavior. Remove or qualify unsupported language. Keep distinct:

- Synthetic controlled evaluation.
- Local integration tests.
- Deployed AWS behavior, which does not exist until Prompt 4 succeeds.
- Model recommendation.
- Human decision.

Never claim formal compliance, a production deployment, live payment-provider integration, production accuracy, or absolute immutability.

DOCUMENTATION

Complete:

- README.md
- DISCLOSURE.md without inventing organizer approval
- SECURITY.md
- PRIVACY.md
- MODEL_CARD.md
- ATTRIBUTIONS.md
- docs/ARCHITECTURE.md
- docs/API_CONTRACT.md
- docs/DATA_CONTRACT.md
- docs/LOCAL_DEVELOPMENT.md
- docs/DEPLOYMENT.md
- docs/TEARDOWN.md
- docs/DEMO_SCRIPT.md
- TEST_REPORT.md

Create an accurate Mermaid architecture diagram and a three-minute demo script covering the problem, one working end-to-end flow, AWS evidence, human authority, cost decision, limitations, and learning.

DEPLOYMENT READINESS

- Ensure Docker inference image builds for Lambda’s target architecture.
- Pin production dependencies and generate lock files.
- Verify the Amplify build definition for the repository’s frontend subdirectory.
- Ensure CloudFormation outputs map exactly to frontend environment variables.
- Add a script that reads stack outputs without exposing secrets.
- Add deployed smoke-test scripts that test health, authentication rejection, scan completion, case retrieval, decision persistence, and audit.
- Add a safe teardown script that resolves an explicit stack name and refuses broad/empty targets.
- Document expected cost-bearing resources and cost controls.

Run every formatter, lint, typecheck, backend/model/unit/integration test, frontend/component/Playwright test, production build, inference-image build, `sam validate --lint`, security scan, and secret scan. Fix failures; do not mark AWS-only checks passed when they were not executed.

Create RELEASE_READINESS.md with:

- GO or NO-GO.
- Exact commands and exit status.
- Pass/fail counts.
- Unexecuted AWS-only checks.
- Security findings.
- Known limitations.
- Required Prompt 4 inputs.
- Expected resources/costs.
- Rollback and teardown procedures.

Return NO-GO if any critical path is mocked in the frontend, if online inference trains, if secrets/PII remain, if infrastructure validation fails, or if any required test fails.
```

## Prompt 4 — Initialize the new repository, deploy AWS, host on Amplify, and push

```text
Read RELEASE_READINESS.md and the complete repository. Proceed only if it says GO and your own rerun confirms GO.

This repository is fresh scaffolding and has no inherited Git history. Before submission in the same problem space as earlier work, require me to confirm that the organizers have approved it or that the disclosure satisfies their decision. Do not invent approval. Do not import or attach the earlier repository history.

PRE-FLIGHT

1. Run `gh auth status`, `aws sts get-caller-identity`, `aws configure get region`, `sam --version`, `docker --version`, `node --version`, and `python3 --version`.
2. Show the GitHub account, AWS account ID, and AWS region; never show credentials.
3. Ask me for any genuinely missing choice, such as repository visibility or region, only if not already configured.
4. Print the exact AWS resources that will be created, which may incur cost, expected scale-to-zero behavior, and the teardown command.
5. Confirm BEDROCK_MODEL_ID is available in the selected region using AWS APIs. Do not guess a model ID.
6. Confirm Docker is running and the final test suite still passes.
7. Stop on any authentication, validation, test, or cost-control failure.

INITIALIZE THE NEW REPOSITORY

1. Ensure no `.git` directory exists before initialization.
2. Ensure no credential, `.env`, local-env.json, `.aws-sam`, `.next`, node_modules, model cache, or private data is staged.
3. Run `git init` using `main` as the initial branch.
4. Create logical, truthful initial commits for the starter, backend/model, frontend, and release documentation based on the actual working tree. Do not backdate commits.
5. Complete DISCLOSURE.md truthfully and include the earlier project URL/dates if applicable.
6. Detect the authenticated GitHub owner using `gh api user --jq .login`.
7. Create a new public repository named `trustgraph-review-aws` with description: `AWS-native human-in-the-loop network-risk investigation demo`.
8. Use `gh repo create` from this source and set the remote name to `origin`.
9. Do not push until local tests and secret scanning pass immediately before the push.

DEPLOY THE BACKEND

1. Use an explicit dev stack name such as `trustgraph-dev`; never derive a destructive target from an empty variable.
2. On the first deployment, create and execute a reviewed change set from `infra/ecr-bootstrap.yaml` against that same stack. Let its `InferenceRepository` logical resource create and own `trustgraph-inference-dev`; do not call `ecr create-repository` and do not use `--resolve-image-repos`.
3. Read the repository URI from the stack output and authenticate Docker to ECR without printing credentials.
4. Build the inference image for Lambda’s required architecture and tag it with the current full commit SHA.
5. Push and verify that immutable tag in the stack-managed repository.
6. Pass the exact repository URI and full-SHA tag as `InferenceImageUri`, then run `sam build`.
7. Update the same stack through a reviewed SAM change set. The full template must preserve the same `InferenceRepository` logical resource, so there is exactly one repository with one CloudFormation owner.
8. Do not use broad administrator policies, public S3 access, wildcard CORS, or plaintext secrets.
9. Wait for CloudFormation to reach a terminal success state.
10. Capture stack outputs and update frontend configuration without committing environment values that should remain deployment settings.
11. If deployment fails, inspect CloudFormation events, correct the cause, and redeploy. Never report partial infrastructure as successful.

HOST THE FRONTEND ON AWS AMPLIFY

1. Connect the newly created GitHub repository to AWS Amplify Hosting using the supported AWS/Amplify flow available in this environment.
2. Configure the monorepo frontend root and amplify.yml correctly.
3. Set only required public frontend values:
   - NEXT_PUBLIC_API_URL
   - NEXT_PUBLIC_AWS_REGION
   - NEXT_PUBLIC_COGNITO_USER_POOL_ID
   - NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID
4. Keep secrets out of Amplify public environment variables.
5. Trigger the Amplify build and wait for terminal success.
6. Obtain the final Amplify domain.
7. Update backend AllowedOrigin to that exact HTTPS origin and redeploy the backend changeset.
8. Trigger/recheck the final Amplify build if configuration changed.

DEPLOYED VERIFICATION

Run and record:

- Public health endpoint succeeds.
- Protected endpoint rejects a signed-out request.
- Cognito analyst sign-in works using a demo account created without committing its password.
- Synthetic scan starts and reaches terminal success.
- Scan endpoint returns server-generated nodes, edges, scores, and evidence.
- Frontend renders the same data.
- Case queue/detail work.
- Supported Bedrock response cites evidence.
- Unsupported question admits insufficient evidence.
- Human decision persists with reviewer and reason.
- Recommendation remains unchanged.
- Audit contains separate records.
- CORS accepts the Amplify origin and rejects an unapproved origin.
- CloudWatch logs share correlation IDs and contain no raw PII.
- Amplify URL works in a clean browser session.

FINALIZE AND PUSH

1. Update README deployment status, URLs, architecture, newly measured results, limitations, demo instructions, and teardown instructions.
2. Never commit demo-user passwords, credentials, secrets, local output files, or environment files.
3. Rerun all tests, builds, SAM validation, secret scanning, and `git diff --check`.
4. Commit final deployment documentation with a truthful current timestamp.
5. Push `main` to `origin`.
6. Verify the repository is public and opens signed out.
7. Verify repository history begins with this new project’s actual creation and no commit was backdated or copied.

RETURN

- GitHub repository URL.
- Amplify application URL.
- API health URL/result.
- AWS account ID and region, but no secrets.
- CloudFormation stack name/status.
- ECR repository and immutable image tag.
- Cognito pool/client IDs.
- AWS services deployed.
- Complete test summary.
- CloudWatch log/alarm locations.
- Known limitations.
- Rollback command.
- Explicit safe teardown command.
- Any manual submission steps still required.

Do not fabricate a URL, successful deployment, model result, approval, or test result. Stop and report the exact blocker if a required permission, connection, service entitlement, or model access is unavailable.
```
