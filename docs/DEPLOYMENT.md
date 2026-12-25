# Deployment readiness (not yet executed)

No AWS deployment has been performed. A deployment needs an explicit stage, allowed frontend origin, Bedrock model ID available in the target region/account, two existing Secrets Manager secret ARNs, optional alarm SNS topic ARN, AWS account/region, and a controlled Cognito test analyst in the `analyst` group. Replace `ACCOUNT_ID` in `infra/iam/` and `samconfig.toml.example` with your account.

## Planned sequence

1. Authenticate AWS CLI to the intended account and verify the caller identity.
2. For the first deployment only, create and review a CloudFormation change set for `infra/ecr-bootstrap.yaml` against the exact `trustgraph-dev` stack, then execute it. This creates logical resource `InferenceRepository` and the private `DeploymentArtifactsBucket` used instead of SAM's separately managed bootstrap stack. Do not call `ecr create-repository` and do not let SAM create a second image repository.
3. Read `InferenceRepositoryUri` from that stack, authenticate Docker to ECR without printing credentials, build the Linux ARM64 inference image, tag it with the current full commit SHA, push it, and verify that immutable tag.
4. Pass that exact URI and 40-character tag as `InferenceImageUri`, build the complete application with `sam build --build-in-source` (the Makefile fetches locked ARM64 wheels, so no container is needed), package into the stack-owned `DeploymentArtifactsBucket`, and review the full SAM change set. Updating the same stack preserves the existing `InferenceRepository` and `DeploymentArtifactsBucket` logical resources and keeps a single CloudFormation owner for ECR.
5. Deploy the reviewed full change set with explicit parameter overrides; never use plaintext secrets or `--resolve-image-repos`.
6. Read non-secret outputs with `scripts/stack_outputs.sh <stack> <region>` and configure the four mapped Amplify variables.
7. Build Amplify from the repository root using `amplify.yml`, whose `appRoot` is `frontend`.
8. Supply a short-lived controlled analyst token and run `scripts/deployed_smoke.sh`.
9. Inspect CloudWatch errors, alarms, state-machine failures, S3 public-access settings, DynamoDB PITR/TTL, Cognito authorizer behavior, and actual cost telemetry.

The bootstrap template and full SAM template intentionally use the same `InferenceRepository` and `DeploymentArtifactsBucket` logical IDs with identical properties. The full template references the manually pushed immutable image through `InferenceImageUri`; SAM does not create or resolve another repository. Packaging uses the explicit stack-owned bucket and does not create the `aws-sam-cli-managed-default` stack.

## Cost-bearing resources and controls

- API Gateway, Lambda, Step Functions Express, EventBridge, Bedrock, CloudWatch, S3, DynamoDB on-demand, ECR storage/scanning, Cognito, and Amplify Hosting can incur charges.
- Lambda inference concurrency is capped at five. DynamoDB is on-demand. ECR retains ten images. Tokenized batches in S3 and their noncurrent versions expire after seven days. Log retention is 14 or 30 days.
- Retained S3 and DynamoDB resources continue to store data and may continue to cost money after stack deletion. No numeric cost estimate is claimed without a deployed workload and account pricing.

## Removing it

```bash
./scripts/teardown_stack.sh trustgraph-dev --confirm=trustgraph-dev ap-south-1
```

The script refuses a name that does not match its confirmation and deletes only that stack. The DynamoDB table and S3 bucket are kept on purpose:
check that nothing in them is needed, then delete them by hand. Secrets, Amplify and the alarm topic are not part of the stack.
