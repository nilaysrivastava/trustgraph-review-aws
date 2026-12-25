#!/usr/bin/env bash
set -euo pipefail

stack_name="${1:-}"
region="${2:-ap-southeast-2}"
if [[ ! "$stack_name" =~ ^[A-Za-z][A-Za-z0-9-]{2,127}$ ]]; then
  echo "Usage: $0 <explicit-stack-name> [region]" >&2
  exit 2
fi

outputs="$(aws cloudformation describe-stacks --stack-name "$stack_name" --region "$region" --query 'Stacks[0].Outputs' --output json)"
value() { jq -er --arg key "$1" '.[] | select(.OutputKey == $key) | .OutputValue' <<<"$outputs"; }

printf 'NEXT_PUBLIC_API_URL=%q\n' "$(value ApiUrl)"
printf 'NEXT_PUBLIC_AWS_REGION=%q\n' "$(value AwsRegion)"
printf 'NEXT_PUBLIC_COGNITO_USER_POOL_ID=%q\n' "$(value UserPoolId)"
printf 'NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID=%q\n' "$(value UserPoolClientId)"
