# Privacy boundary

This repository uses synthetic data only. The fixtures contain fictional aliases, `.example` domains, and RFC 5737 documentation IP ranges. They must not be replaced with personal or production payment data.

## Data flow

1. A bounded request may contain direct identifiers in memory at the API boundary.
2. The backend normalizes and HMAC-tokenizes account aliases, emails, contacts, devices, card fingerprints, IPs, VPAs, and beneficiaries.
3. Only sanitized events are written to S3 or passed to graph projection and inference.
4. DynamoDB stores opaque tokens, short display aliases, structural evidence, recommendations, human decisions, and audit records.
5. The frontend receives opaque graph nodes, scores, evidence IDs, and separate recommendation/decision records.
6. Bedrock receives bounded evidence only and never the raw analyst question.

Sanitized demonstration inputs have a seven-day S3 lifecycle rule. Versioned noncurrent copies under that prefix also expire after seven days. DynamoDB and the bucket are retained on stack deletion to prevent accidental loss; deliberate teardown of retained data is a separate operator action.

No privacy, RBI, PCI DSS, or other formal compliance certification is claimed. No retention behavior has been observed in AWS because the stack has not been deployed.
