# Data and model contracts

## Identifier handling

Normalize then HMAC-tokenize email, contact, device, card fingerprint, IP, VPA, and beneficiary identifiers before storage. Keep the HMAC secret outside source control. Display short opaque aliases in the UI.

## DynamoDB access patterns

- `PK=SCAN#<id>`, `SK=META`
- `PK=SCANREQUEST#<reviewer-and-key-hash>`, `SK=META`
- `PK=CASE#<id>`, `SK=META`
- `PK=CASE#<id>`, `SK=RECOMMENDATION#<timestamp>`
- `PK=CASE#<id>`, `SK=DECISION#<timestamp>`
- `PK=AUDIT#<yyyy-mm>`, `SK=<timestamp>#<uuid>`
- `PK=IDEMPOTENCY#<event-id>`, `SK=META`

`GSI1` partitions cases and scans by status with chronological sort keys. `GSI2` supports scan-to-case lookup and the chronological audit ledger. Request handlers use `GetItem` or `Query`; they do not issue DynamoDB table scans. TTL is attached only to disposable webhook and analyst-scan idempotency records.

Nodes and edges are bounded fields on the scan metadata item in this demonstration; chat responses are not persisted. Those are deliberate current contracts, not future access patterns presented as implemented behavior.

## Model bundle

Online inference must load, not train:

- `model_state.pt`
- `feature_schema.json`
- `normalization.json`
- `thresholds.json`
- `model_card.json`

The offline and online feature builders must share the same implementation or pass a fixture-based parity test. Normalization statistics are fitted only on training data.

## Evidence contract

Every claim contains:

- `evidenceId`
- `claim`
- `sourceType`
- `sourceRef`
- bounded `attributes`

Bedrock may paraphrase only these evidence objects. Unsupported questions must return an explicit evidence-unavailable response.
