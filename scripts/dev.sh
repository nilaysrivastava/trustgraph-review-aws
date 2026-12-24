#!/usr/bin/env bash
# Run the API and the web app together for local development. Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'kill 0' EXIT
"${PYTHON:-python3.12}" -m scripts.local_api --port 3001 &
cd frontend
NEXT_PUBLIC_API_URL=http://127.0.0.1:3001 NEXT_PUBLIC_AWS_REGION=local NEXT_PUBLIC_COGNITO_USER_POOL_ID=local \
  NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID=local NEXT_PUBLIC_TEST_AUTH_MODE=true npm run dev -- --hostname 127.0.0.1 --port 3100
