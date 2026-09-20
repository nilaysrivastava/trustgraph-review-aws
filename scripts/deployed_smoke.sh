#!/usr/bin/env bash
set -euo pipefail

api_url="${TRUSTGRAPH_API_URL:-}"
token="${TRUSTGRAPH_TEST_BEARER_TOKEN:-}"
fixture="${TRUSTGRAPH_FIXTURE:-sample-data/synthetic-payments.json}"
if [[ ! "$api_url" =~ ^https:// ]] || [[ -z "$token" ]] || [[ ! -f "$fixture" ]]; then
  echo "Set TRUSTGRAPH_API_URL, TRUSTGRAPH_TEST_BEARER_TOKEN, and optionally TRUSTGRAPH_FIXTURE." >&2
  exit 2
fi

curl -fsS "$api_url/health" | jq -e '.status == "ok"' >/dev/null
unauthorized="$(curl -sS -o /dev/null -w '%{http_code}' "$api_url/v1/cases")"
[[ "$unauthorized" == "401" || "$unauthorized" == "403" ]]

auth=(-H "authorization: Bearer $token" -H 'content-type: application/json')
scan="$(curl -fsS "${auth[@]}" -H "x-idempotency-key: deployed-smoke-$(date +%s)" --data-binary "@$fixture" "$api_url/v1/scans")"
scan_id="$(jq -er '.scanId' <<<"$scan")"
for _attempt in $(seq 1 24); do
  scan="$(curl -fsS "${auth[@]}" "$api_url/v1/scans/$scan_id")"
  status="$(jq -er '.status' <<<"$scan")"
  [[ "$status" == "succeeded" ]] && break
  [[ "$status" == "failed" ]] && { echo "Scan failed safely." >&2; exit 1; }
  sleep 5
done
[[ "$(jq -r '.status' <<<"$scan")" == "succeeded" ]]

cases="$(curl -fsS "${auth[@]}" "$api_url/v1/cases?status=open&limit=1")"
case_id="$(jq -er '.items[0].caseId' <<<"$cases")"
case_record="$(curl -fsS "${auth[@]}" "$api_url/v1/cases/$case_id")"
version="$(jq -er '.version' <<<"$case_record")"
recommendation_id="$(jq -er '.recommendation.recommendationId' <<<"$case_record")"
decision_body="$(jq -nc --argjson version "$version" '{decision:"clear",reason:"Deployed smoke-test reviewer decision.",expectedVersion:$version}')"
curl -fsS "${auth[@]}" --data "$decision_body" "$api_url/v1/cases/$case_id/decision" | jq -e '.decision == "clear"' >/dev/null
resolved="$(curl -fsS "${auth[@]}" "$api_url/v1/cases/$case_id")"
[[ "$(jq -r '.recommendation.recommendationId' <<<"$resolved")" == "$recommendation_id" ]]
curl -fsS "${auth[@]}" "$api_url/v1/audit?caseId=$case_id" | jq -e '[.items[].eventType] | contains(["MODEL_RECOMMENDATION_CREATED","HUMAN_DECISION_RECORDED"])' >/dev/null
echo "Deployed smoke flow passed for scan $scan_id and case $case_id."
