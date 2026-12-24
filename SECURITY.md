# Security and privacy

Synthetic data only. Do not load real payment data. Report problems privately through GitHub security advisories.

| Threat | Control | Checked by |
|---|---|---|
| Stranger creates an account | Admin-created Cognito users only | `test_infra.py` |
| Signed-in user exceeds their role | `analyst` writes, `auditor` reads, no role means no access | `test_api.py::test_roles` |
| Reviewer reverses their own decision unseen | A different person must overturn; both decisions stay | `test_api.py` |
| Audit trail edited | Written in the decision's transaction; IAM denies update and delete on `AUDIT#` items | `test_infra.py` |
| Leaked database reveals identifiers | HMAC-SHA256 tokens, separated by field, key in Secrets Manager | `test_domain.py`, `test_api.py` |
| Identifiers in logs | Bodies and exception messages are never logged | `test_api.py` |
| Webhook forged or replayed | Signature over time, event ID and body; five-minute window; one scan per event ID | `test_api.py` |
| Request replayed with other data | Idempotency key bound to a body fingerprint | `test_api.py` |
| Prompt injection through a question | Model has no tools or authority; output must cite known evidence and use only its numbers | `test_domain.py` |
| Personal data sent to the language model | Emails, UPI IDs, phone, card and IP numbers are redacted first. Names are not detected | `test_domain.py` |
| Login link redirects to a phishing site | Same-site paths only | `redirect.test.ts`, browser test |
| Tampered model file | SHA-256 checked on load, no pickle | `test_model.py` |
| Oversized or malformed input | 512 KB, 500 events, unknown fields rejected, API throttling | `test_api.py` |
| Vulnerable or altered dependency | Hash-locked Python, npm lockfile, audits, pinned action commits | CI |

IAM stops updates and deletes of audit items, but not a `PutItem` that replaces one; application writes are conditional, and
point-in-time recovery covers the rest. No compliance certification is claimed.

Retention: batches 7 days in S3, identifier history 30 days, logs 14 to 30 days. Cases, decisions and audit events are kept.
