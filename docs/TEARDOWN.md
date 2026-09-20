# Safe teardown

```bash
./scripts/teardown_stack.sh trustgraph-dev --confirm=trustgraph-dev ap-south-1
```

The script rejects empty, broad, malformed, or mismatched targets, resolves the exact CloudFormation stack ARN, deletes only that stack, and waits for completion.

The DynamoDB table and S3 bucket use `Retain`. After exporting or verifying that their contents are no longer needed, resolve their exact names from the former stack outputs or deployment record, inspect them, and delete them through a separately approved operation. ECR images may also require explicit cleanup if CloudFormation cannot remove a non-empty repository. Confirm Amplify applications, CloudWatch log groups, alarms, Secrets Manager secrets, and SNS topics according to their ownership; the two input secrets and optional topic are external and must not be deleted automatically.

Rollback before deletion means redeploying the previously reviewed template/image version. Human decisions and recommendations remain separate retained records; do not overwrite one to simulate rollback.
