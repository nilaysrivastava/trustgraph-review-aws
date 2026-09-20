# Security policy and release-candidate controls

## Scope

TrustGraph Review is a synthetic demonstration, not a deployed production service. Report suspected vulnerabilities privately to the repository owner; no public security contact has been supplied yet.

## Implemented controls

- API Gateway HTTP API uses a Cognito JWT authorizer by default. Only `/health` is public; `/v1/webhooks/razorpay` uses timestamped HMAC verification instead.
- Analyst scan creation requires a reviewer-scoped `x-idempotency-key`. Webhook event IDs and analyst scan request records expire after 24 hours through DynamoDB TTL.
- Direct identifiers are normalized and HMAC-tokenized before DynamoDB, S3, evidence, logs, or model inference. API responses expose opaque aliases only.
- Webhook signatures use `hmac.compare_digest`, a five-minute timestamp window, and a conditional idempotency claim.
- Recommendation, decision, and audit event writes are separate. Case/recommendation creation and decision persistence use conditional DynamoDB transactions; audit events use conditional puts.
- The S3 bucket enables AES-256 server-side encryption, versioning, all four public-access blocks, and an explicit deny for insecure transport.
- DynamoDB enables encryption at rest, point-in-time recovery, and TTL. Application code sets `expiresAt` only on disposable webhook and scan-request idempotency items.
- Bedrock receives at most ten bounded evidence objects and a fixed safe instruction. It does not receive the analyst's raw question, raw events, account tokens, emails, phone numbers, full IPs, device IDs, or card fingerprints.
- CloudWatch log retention is explicit. API and workflow-failure alarms are defined. Step Functions error logging excludes execution data.

## IAM review

No IAM `Allow` statement grants `Action: "*"` or `Resource: "*"`. SAM managed policies scope DynamoDB access to the application table (and its `index/*` resources, an AWS-required wildcard suffix for table indexes), S3 access to the one artifact bucket, secret reads to two configured secret ARNs, EventBridge publication to one bus, Lambda invocation to two functions, and Bedrock invocation to one configured foundation-model ARN.

The S3 bucket policy deliberately uses `Principal: "*"` and `Action: "s3:*"` only in a `Deny` statement conditioned on `aws:SecureTransport=false`; this is the standard resource-policy shape needed to reject insecure access by every principal and operation. It grants no access.

## Local verification

Run `./scripts/check-no-secrets.sh`, dependency audits, Ruff, mypy, pytest, frontend lint/typecheck/tests, `cfn-lint`, `sam validate --lint`, and the ARM64 Docker build. CI repeats these checks and adds Gitleaks. Local scans cannot prove deployed IAM evaluation, Cognito configuration, CloudTrail behavior, secret rotation, or runtime network controls.
