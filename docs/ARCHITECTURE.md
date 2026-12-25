# Architecture

```mermaid
flowchart LR
    Site[Static website on Amplify] --> API
    Analyst -->|Cognito JWT with role| API[API Gateway + API Lambda]
    Guest -->|signed one-day session| API
    Sender[Payment system] -->|signed webhook| API
    API -->|tokenized batch| S3[(S3)]
    API -->|scan record, idempotency claim| DDB[(DynamoDB)]
    API -->|scan ID| Bus[EventBridge]
    Bus --> SF[Step Functions Express]
    Bus -.->|undeliverable| DLQ[SQS dead letters + alarm]
    SF -->|1 prepare| W[Workflow Lambda]
    SF -->|2 score| M[Inference Lambda]
    SF -->|3 finalize| W
    W <--> DDB
    W <--> S3
    M <--> S3
    API -.->|redacted question + evidence| Bedrock[Bedrock, optional]
```

## One scan

1. **Accept.** The API validates up to 500 events, replaces identifiers with keyed tokens, claims the idempotency key, stores the batch and
   publishes the scan ID. The caller gets `202`.
2. **Prepare.** Look up other accounts seen in the last 30 days with any of the same tokens, so a ring split over several batches is still
   one ring.
3. **Score.** Build the account-identifier graph, score each account, group flagged accounts into rings, and explain each ring.
4. **Finalize.** Open one case per ring, remember the batch's identifiers, and mark the scan done.

States pass only the scan and workspace IDs; documents live in S3. Each step can run twice safely, because EventBridge and Express workflows deliver at least
once: case IDs are derived from scan and members, writes are conditional, and a finished scan cannot be reopened.

## DynamoDB: one table

| Item | PK | SK | Index |
|---|---|---|---|
| Scan | `SCAN#id` | `META` | GSI1 `SCANMONTH#yyyy-mm` by time |
| Case (with latest decision) | `CASE#id` | `META` | GSI1 `CASESTATUS#open` or `#resolved` by time |
| Original recommendation | `CASE#id` | `RECOMMENDATION` | |
| Every decision ever made | `CASE#id` | `DECISION#version` | |
| Audit event | `AUDIT#yyyy-mm` | `time#id` | GSI2 `AUDITCASE#caseId` by time |
| Idempotency claim (expires) | `CLAIM#hash` | `META` | |
| Identifier history (expires) | `LINK#type#token` | account token | |
| Dashboard counters | `COUNTERS` | `SHARD#0-9` | |

A guest's items have the same shape with `GUEST#workspace#` in front of every partition key and an expiry of one day. Their documents live under
`guests/workspace/` in S3. `ALLOWANCE#` items count guest scans.

- A decision, the case change, the audit event and the counters commit in **one transaction**. There is no state in which one exists
  without the others.
- Counters are spread over ten items, so simultaneous decisions rarely collide. Collisions are retried.
- Graphs go to S3 because they can exceed DynamoDB's 400 KB item limit.
- Requests use `GetItem` and `Query`, never `Scan`; IAM does not allow `Scan`.

## Code

| Path | Role |
|---|---|
| `backend/domain` | Models, tokenization, roles. No I/O. |
| `backend/services` | Scan pipeline, decisions, chat, precedents |
| `backend/repositories` | In-memory and AWS storage behind one interface and **one shared contract test suite** |
| `backend/functions`, `inference` | Thin Lambda entry points |
| `model_pipeline` | Data generator, graph, features, training (torch), serving (numpy), ring analysis |
| `frontend` | Next.js analyst workspace |
| `infra/template.yaml` | AWS SAM stack |

## What has been verified

**On every push:** unit, contract, browser and packaging tests. The AWS adapter and all Lambda handlers run against emulated DynamoDB, S3,
EventBridge and Secrets Manager (moto), on a table created from the real template.

**On the live stack** (Sydney, 25 December 2026):

- [`scripts/deployed_smoke.sh`](../scripts/deployed_smoke.sh) passes: scan, question, decision, overturn, audit trail, and every request that must
  be refused.
- After six guest scans all 4,422 stored items were inside guest workspaces, had an expiry and held no raw identifier.
- Forty guest sessions requested at once: 12 opened, 28 were throttled.
- The sample scan (145 accounts, 478 payments) takes 4 to 6 seconds in a browser, or 11 after a quiet period. Of about 3 seconds on the server, the
  history lookup takes 1.5, scoring 0.3 and saving 1.1. A typical API call takes about 10 ms.
- The guest allowance held under pressure: in five runs of 20 simultaneous requests with a limit of 3, exactly 3 were granted each time.

The first deployment failed and rolled back: the state machine's role could not write its own log. Emulated services had accepted it. A test now
checks for that permission. The history lookup first took 4 seconds; measuring showed it was short of CPU, so that function now has a whole one.

**Not verified:** heavy traffic, the monthly cost over time, a restore from backup, and Bedrock answers, which are switched off.
