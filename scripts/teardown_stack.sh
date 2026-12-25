#!/usr/bin/env bash
set -euo pipefail

stack_name="${1:-}"
confirmation="${2:-}"
region="${3:-ap-southeast-2}"
if [[ ! "$stack_name" =~ ^[A-Za-z][A-Za-z0-9-]{2,127}$ ]] || [[ "$confirmation" != "--confirm=$stack_name" ]]; then
  echo "Usage: $0 <explicit-stack-name> --confirm=<same-stack-name> [region]" >&2
  exit 2
fi

stack_id="$(aws cloudformation describe-stacks --stack-name "$stack_name" --region "$region" --query 'Stacks[0].StackId' --output text)"
[[ "$stack_id" == arn:aws:cloudformation:*:stack/"$stack_name"/* ]] || { echo "Resolved stack does not exactly match." >&2; exit 1; }
echo "Deleting exactly: $stack_id"
aws cloudformation delete-stack --stack-name "$stack_id" --region "$region"
aws cloudformation wait stack-delete-complete --stack-name "$stack_id" --region "$region"
echo "Stack deleted. Retained DynamoDB/S3 resources require deliberate, separately confirmed cleanup."
