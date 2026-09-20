# Target AWS architecture

```mermaid
flowchart LR
    Analyst[Analyst browser] -->|Cognito JWT| API[API Gateway HTTP API]
    Webhook[Synthetic webhook caller] -->|Timestamped HMAC| API
    API --> Ingest[API Lambda\nvalidate + tokenize]
    Ingest -->|sanitized payload| S3[(Encrypted versioned S3)]
    Ingest -->|scan metadata| DDB[(Encrypted DynamoDB)]
    Ingest --> Bus[EventBridge bus]
    Bus --> SF[Step Functions Express]
    SF --> Workflow[Workflow Lambda]
    SF --> Infer[ARM64 inference Lambda image]
    Infer --> Bundle[Versioned load-only bundle]
    Workflow --> DDB
    API -->|bounded evidence only| Bedrock[Bedrock Converse]
    API --> Logs[CloudWatch logs + alarms]
    SF --> Logs
    DDB --> API --> Analyst
```

## Services

- AWS Amplify Hosting: Next.js frontend.
- Amazon Cognito: analyst authentication.
- Amazon API Gateway HTTP API: public API boundary.
- AWS Lambda: validation, ingestion, cases, decisions, audit, metrics, and chat.
- AWS Lambda container image in Amazon ECR: versioned graph inference.
- AWS Step Functions Express: scan orchestration.
- Amazon EventBridge: scan-request events.
- Amazon DynamoDB: scan records (including returned graph summaries), cases, recommendations, decisions, audit events, and idempotency records.
- Amazon S3: sanitized scan inputs with a seven-day lifecycle rule.
- Amazon Bedrock Runtime: evidence-bounded explanation and chat.
- Amazon CloudWatch: logs, metrics, traces, and alarms.
- AWS Secrets Manager: webhook and tokenization secret references supplied as parameters.
- AWS SAM/CloudFormation: repeatable infrastructure.

## Scan flow

1. Frontend sends a valid request through API Gateway.
2. Ingestion Lambda authenticates or verifies webhook signature, enforces idempotency, validates the schema, and tokenizes identifiers.
3. Sanitized input is stored in S3 and scan metadata in DynamoDB.
4. EventBridge starts the Step Functions workflow.
5. Workflow builds an account projection and ordered feature tensor.
6. Inference Lambda loads a versioned artifact; it never trains online.
7. Deterministic evidence extraction creates review cases.
8. Frontend polls scan status and renders returned nodes and edges.
9. Human decisions are new records, never updates to recommendations.

## App Runner decision

Start with a Lambda container because the demonstration should scale to zero. Use App Runner only if measured cold-start/package behavior makes the inference Lambda unreliable. Document the cost trade-off before changing the architecture.

## Release-candidate implementation status

The repository includes these target resources plus a deterministic local HTTP adapter used only for browser-to-backend tests. Local tests prove the application service path with an in-memory repository; they do not prove API Gateway, IAM, Cognito, EventBridge delivery, Step Functions execution, Lambda cold starts, DynamoDB/S3 semantics, Bedrock access, CloudWatch alarms, cost, or latency in AWS.

SAM's DynamoDB managed policy requires a resource suffix for the table's indexes; that is the only resource wildcard expected in generated IAM. The bucket policy's broad principal/action appears only in a conditional deny of insecure transport and grants nothing.
