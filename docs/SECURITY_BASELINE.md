# Security baseline

- Cognito JWT authorizer on every analyst route.
- Constant-time HMAC comparison for webhook signatures.
- Timestamp window, replay prevention, and idempotency records.
- Request body, list, query, and output limits.
- PII tokenization before logs, DynamoDB, S3, or Bedrock.
- S3 block-public-access and encryption.
- DynamoDB encryption and point-in-time recovery.
- Least-privilege IAM; no blanket actions.
- Secrets Manager or SSM reference, never plaintext templates.
- Restricted CORS using the Amplify domain.
- Structured logs with correlation IDs and no raw payloads.
- Conditional writes for audit and decision events.
- Explicit CloudWatch log retention and failure alarms.
- Dependency, secret, and infrastructure scanning in CI.

