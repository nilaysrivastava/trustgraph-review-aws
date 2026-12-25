#!/usr/bin/env bash
# Walk the whole review flow on a deployed API as a guest. Needs no credentials and leaves only data that expires in a day.
set -euo pipefail
cd "$(dirname "$0")/.."

api="${1:-}"
if [[ ! "$api" =~ ^(https://|http://127\.0\.0\.1:) ]]; then
  echo "Usage: $0 <api-url>" >&2
  exit 2
fi
status() { curl -sS -o /dev/null -w '%{http_code}' "$@"; }
check() { [[ "$2" == "$3" ]] || { echo "FAILED: $1 (expected $3, got $2)" >&2; exit 1; }; echo "ok  $1"; }

check "health" "$(curl -fsS "$api/health" | jq -r .status)" ok
check "staff routes need a sign-in" "$(status "$api/v1/cases")" 401
check "guest routes need a session" "$(status "$api/v1/guest/cases")" 401
check "unsigned webhooks are refused" "$(status -X POST -d '{}' "$api/v1/webhooks/payments")" 401

session="$(curl -fsS -X POST "$api/v1/guest/session")"
first=(-H "authorization: Bearer $(jq -er '.reviewers[0].token' <<<"$session")" -H 'content-type: application/json')
second=(-H "authorization: Bearer $(jq -er '.reviewers[1].token' <<<"$session")" -H 'content-type: application/json')
guest="$api/v1/guest"
check "a guest token opens no staff route" "$(status "${first[@]}" "$api/v1/cases")" 401

started=$SECONDS
scan="$(curl -fsS "${first[@]}" -H "x-idempotency-key: smoke-$(date +%s)" --data-binary @sample-data/synthetic-payments.json "$guest/scans")"
scan_id="$(jq -er .scanId <<<"$scan")"
for _ in $(seq 60); do
  scan="$(curl -fsS "${first[@]}" "$guest/scans/$scan_id")"
  [[ "$(jq -r .status <<<"$scan")" =~ ^(succeeded|failed)$ ]] && break
  sleep 1
done
check "scan of the sample batch, $((SECONDS - started)) s" "$(jq -r .status <<<"$scan")" succeeded

case_id="$(jq -er '.caseIds[0]' <<<"$scan")"
case_url="$guest/cases/$case_id"
recommendation="$(curl -fsS "${first[@]}" "$case_url" | jq -er .recommendation.recommendationId)"
decide() { jq -nc --arg d "$1" --argjson v "$2" '{decision:$d,reason:"Deployed smoke test decision.",expectedVersion:$v}'; }
check "answers cite stored evidence" "$(curl -fsS "${first[@]}" -d '{"question":"Which identifiers are shared?"}' "$case_url/chat" | jq '.evidenceIds | length > 0')" true
check "a reviewer decides" "$(status "${first[@]}" -d "$(decide flag 0)" "$case_url/decision")" 201
check "the same reviewer cannot overturn" "$(status "${first[@]}" -d "$(decide clear 1)" "$case_url/decision")" 403
check "another reviewer can" "$(status "${second[@]}" -d "$(decide clear 1)" "$case_url/decision")" 201
check "the recommendation is unchanged" "$(curl -fsS "${first[@]}" "$case_url" | jq -r .recommendation.recommendationId)" "$recommendation"
check "all three events are in the audit trail" "$(curl -fsS "${first[@]}" "$guest/audit?caseId=$case_id" | jq '.items | length')" 3

stranger="$(curl -fsS -X POST "$api/v1/guest/session" | jq -er '.reviewers[0].token')"
check "another guest cannot open the case" "$(status -H "authorization: Bearer $stranger" "$case_url")" 404
