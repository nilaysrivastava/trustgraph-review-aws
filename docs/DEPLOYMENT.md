# Deployment

One CloudFormation stack holds everything: the API, the functions, the data stores, sign-in, the secrets, the alarms and the website. It is
created in two steps, because the API must know the website's address and the website must know the API's.

Needs AWS CLI v2, SAM CLI, Python 3.12, Node 22 and an account signed in with permission to create these resources. No Docker.

```bash
export AWS_REGION=ap-southeast-2 STACK=trustgraph-demo STAGE=demo
```

## 1. Bootstrap

Creates the packaging bucket and an empty web app, whose address step 2 needs.

```bash
aws cloudformation deploy --stack-name $STACK --template-file infra/bootstrap.yaml --parameter-overrides StageName=$STAGE
aws cloudformation describe-stacks --stack-name $STACK --query 'Stacks[0].Outputs'
```

## 2. The whole stack

The Makefile fetches locked ARM64 wheels, so the packages are the same from any computer.

```bash
sam build --template-file infra/template.yaml
sam deploy --stack-name $STACK --s3-bucket <DeploymentArtifactsBucketName> --capabilities CAPABILITY_IAM \
  --parameter-overrides StageName=$STAGE AllowedOrigin=<WebUrl> ReleaseCommit=$(git rev-parse HEAD)
```

| Parameter | Meaning |
|---|---|
| `GuestScansPerDay` | Scans all guests together may start in a day, 200 by default. `0` stops guest scans. |
| `InferenceConcurrency` | Reserved concurrency for scoring. New accounts allow only 10 at once in total and cannot reserve any, so the default is none. |
| `BedrockModelId`, `BedrockResourceArns` | Optional. Without them questions are answered by quoting stored evidence. Guests never reach the model. |
| `AlarmTopicArn` | Optional SNS topic for the four alarms. |

## 3. The website

A folder of static files, built with the stack's public addresses and uploaded to Amplify Hosting.

```bash
set -a; eval "$(./scripts/stack_outputs.sh $STACK $AWS_REGION)"; set +a
(cd frontend && npm ci && npm run build && cd out && zip -qr ../site.zip .)
aws amplify create-deployment --app-id <WebAppId> --branch-name main      # returns jobId and zipUploadUrl
curl --upload-file frontend/site.zip "<zipUploadUrl>"
aws amplify start-deployment --app-id <WebAppId> --branch-name main --job-id <jobId>
```

## 4. Check it

```bash
./scripts/deployed_smoke.sh <ApiUrl>
```

It works through the whole review as a guest: scan, question, decision, overturn, audit trail, and the requests that must be refused. It needs
no credentials.

## 5. Staff accounts

Nobody can register. An administrator creates the user, Cognito emails a temporary password, and the user replaces it at the first sign-in.

```bash
aws cognito-idp admin-create-user --user-pool-id <UserPoolId> --username <email> --user-attributes Name=email,Value=<email> Name=email_verified,Value=true
aws cognito-idp admin-add-user-to-group --user-pool-id <UserPoolId> --username <email> --group-name analyst
```

## What it costs

Nothing runs while nobody uses it. The two secrets are the only fixed price, $0.40 a month each. Everything else is billed per use, and guest
traffic is bounded by gateway throttling, ten scans per workspace and the daily cap.

## Removing it

```bash
./scripts/teardown_stack.sh $STACK --confirm=$STACK $AWS_REGION
```

The script refuses a name that does not match its confirmation. The table, both buckets and the tokenization secret are kept on purpose: check
that nothing in them is needed, then delete them by hand.
