# Release readiness

## Decision: GO for a controlled Prompt 4 deployment attempt

This is not a production GO and not evidence of an existing deployment. Every local release gate passed, the critical frontend path is unmocked, online inference is load-only, secret/PII checks are clean, the ARM64 image builds and runs, and SAM/CloudFormation validation passes. AWS-only behavior must still pass the deployed smoke and operator review before any stronger status is used.

## Gate summary

- Python: 25/25 tests passed; formatting, Ruff, and strict mypy passed.
- Frontend: 6/6 unit/component tests and 15/15 Playwright tests passed. The 3 accessibility tests also pass as a separately executed subset.
- Infrastructure: `cfn-lint` and `sam validate --lint` passed.
- Image: digest-pinned Linux ARM64 Lambda image built and loaded `structural-risk-v1` to return two smoke predictions.
- Dependencies: npm reported 0 vulnerabilities; pip-audit reported no known vulnerabilities in the production Python lock.
- Secrets: repository pattern scan and pinned Gitleaks scan found no leaks. Only fictional aliases, `.example` names, and RFC 5737 addresses occur in demonstration fixtures. A public-IP-shaped string appears only as a negative privacy test sentinel and is asserted absent from the Bedrock prompt.
- Full commands and exit statuses are recorded in [TEST_REPORT.md](TEST_REPORT.md).

## Security findings

No credential, secret, private key, unexpected environment file, or personal dataset was found in candidate source files. Request logs contain method, route, and correlation ID—not bodies—and tests assert raw identifiers do not appear. HMAC tokenization precedes persistence, inference, evidence, and chat. Bedrock receives at most ten bounded evidence objects and a fixed safe question, never the raw analyst question.

The target S3 bucket enables AES-256 encryption, versioning, all public-access blocks, TLS-only access, and a seven-day sanitized-input lifecycle. DynamoDB enables encryption and PITR; application code writes TTL only on webhook and analyst-scan idempotency records. Recommendation and decision items are separate, and case, recommendation, decision, audit, replay, and scan-request writes use conditions. Analyst routes inherit Cognito JWT protection; health is public and the webhook is timestamped HMAC-protected. CORS accepts one parameterized non-wildcard origin. Logs have 14/30-day retention and API/workflow alarms exist.

No IAM allow statement uses blanket action or resource. SAM's DynamoDB managed policy expands to the named table and `index/*`; the suffix is required to query that table's GSIs. The bucket policy uses wildcard principal/action only in a TLS-conditioned `Deny`, which grants no access.

## Unexecuted AWS-only checks

- Caller/account/region verification and IAM change-set review.
- `sam build --use-container`, packaging, deployment, and rollback of a real stack.
- Cognito JWT verification and analyst setup on the deployed HTTP API.
- EventBridge delivery, Step Functions Express stage/failure behavior, Lambda cold starts, and reserved concurrency.
- DynamoDB conditional/TTL/PITR behavior and S3 encryption/public-access/lifecycle behavior in AWS.
- Bedrock model availability, Converse authorization, timeout behavior, and real output quality.
- CloudWatch log contents, alarm transitions, X-Ray traces, Amplify build/hosting, latency, quotas, and actual cost.
- `scripts/deployed_smoke.sh` and teardown against an explicit stack.

## Known limitations

- All data, labels, results, and displayed demo structures are synthetic. The model is not calibrated or validated for real payment activity.
- The structural implementation is a carefully tested mean-neighbor GraphSAGE-style equivalent with a small logistic readout; `model_state.pt` is a versioned JSON state file, not a PyTorch checkpoint.
- Local browser proof uses an in-memory repository and a development-only authentication seam. Process restart clears local state; browser refresh does not.
- Local chat uses the deterministic fallback because no Bedrock client is configured. Unit/integration tests cover bounded prompts, supported/unsupported evidence, malformed output, and timeout fallback; live Bedrock is untested.
- Auxiliary browser tests use route interception for adverse UI states; the dedicated critical flow does not.
- ESLint 9.39.1 is the newest locked line compatible with the installed Next.js React lint plugin but is upstream-deprecated; npm reports no known vulnerability. Upgrade when the plugin supports ESLint 10.
- Operational metric aggregation is suitable for this bounded demonstration, not an unbounded analytics workload.
- AES-256 service-managed encryption is used; no customer-managed KMS key or key-rotation claim is made.

## Required Prompt 4 inputs

- Explicit AWS account and region plus verified CLI identity.
- Explicit stack name and stage name.
- Exact HTTPS frontend origin for CORS.
- Bedrock model ID enabled and available in that account/region.
- Existing Secrets Manager ARNs for independent webhook and tokenization HMAC keys.
- Optional existing SNS alarm-topic ARN.
- Controlled Cognito analyst email and a short-lived test token/session procedure.
- Amplify application/branch choice, spending expectations, and approval to create cost-bearing resources.
- Explicit authorization to deploy and, later, to tear down the named stack and any retained data.

## Expected resources and cost controls

Cost-bearing resources include API Gateway HTTP API, Cognito, zip and image Lambdas, ECR, EventBridge, Step Functions Express, DynamoDB on-demand, S3, Bedrock, CloudWatch/X-Ray, Amplify Hosting, and optionally SNS. Controls include inference concurrency capped at five, on-demand DynamoDB, ten-image ECR retention, seven-day sanitized S3 input lifecycle, and 14/30-day log retention. No cost amount is claimed before measuring a deployed workload. Retained S3 and DynamoDB resources can continue to cost money after stack deletion.

## Rollback and teardown

Rollback means redeploying the previously reviewed template and image digest; it must not overwrite recommendation or human-decision history. For removal, run `scripts/teardown_stack.sh <exact-stack-name> --confirm=<exact-stack-name> <region>`. The script resolves and verifies the exact stack ARN before deletion. DynamoDB and S3 use `Retain`; inspect, export if necessary, and delete those exact resources only through a separate approved action. Inspect non-empty ECR, Amplify, logs, alarms, and externally owned secrets/SNS resources independently.
