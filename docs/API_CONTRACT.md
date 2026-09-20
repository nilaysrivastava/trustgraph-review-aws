# API contract

Prefix application endpoints with `/v1`.

| Method | Route | Authentication | Purpose |
|---|---|---|---|
| GET | `/health` | Public | Version and basic health |
| POST | `/v1/scans` | Cognito JWT | Start synthetic/upload scan |
| GET | `/v1/scans/{scanId}` | Cognito JWT | Scan status and results |
| POST | `/v1/webhooks/razorpay` | HMAC | Idempotent webhook ingestion |
| GET | `/v1/cases` | Cognito JWT | Paginated/filterable queue |
| GET | `/v1/cases/{caseId}` | Cognito JWT | Evidence, precedent, and history |
| POST | `/v1/cases/{caseId}/decision` | Cognito JWT | Human decision with reason |
| POST | `/v1/cases/{caseId}/chat` | Cognito JWT | Bedrock grounded response |
| GET | `/v1/audit` | Cognito JWT | Paginated event ledger |
| GET | `/v1/metrics` | Cognito JWT | Operational metrics |

The executable schema is [`openapi.yaml`](./openapi.yaml). Pydantic boundary models and handler tests remain the implementation source of truth; changes to either must update this document and the OpenAPI contract together.

## Query contracts

- `GET /v1/cases`: `limit` (1–100), opaque `cursor`, `status` (`open|resolved`), `pattern`, `scoreBand` (`low|medium|high`), inclusive ISO `dateFrom`/`dateTo`, and bounded `search`. Date-only upper bounds include the complete named day. Search covers opaque case IDs and display aliases only.
- `GET /v1/audit`: `limit` (1–100), opaque `cursor`, `caseId`, `actorId`, `eventType`, and inclusive ISO `dateFrom`/`dateTo`; date-only upper bounds include the complete named day.
- `GET /v1/metrics` returns stored-record totals/distributions plus at most five recent scan summaries and five recent case summaries. It never contains hard-coded operational values.

## Error envelope

```json
{
  "code": "VALIDATION_ERROR",
  "message": "The request is invalid.",
  "requestId": "uuid",
  "details": [{"field": "events", "message": "At least one event is required."}]
}
```

## Core rules

- Validate requests and responses at boundaries.
- Use opaque UUID/ULID identifiers.
- Enforce body-size and pagination limits.
- Never return raw stored secrets or direct identifiers.
- Propagate `x-request-id`.
- Require `x-idempotency-key` on analyst scan creation; the same reviewer/key pair returns the original scan for 24 hours.
- Use cursor pagination rather than unbounded scans.
- Use optimistic/conditional writes for human decisions.
