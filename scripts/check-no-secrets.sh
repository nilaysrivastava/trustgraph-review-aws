#!/usr/bin/env bash
set -euo pipefail

pattern='(AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|aws_secret_access_key|BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY|gh[pousr]_[A-Za-z0-9_]{30,}|xox[baprs]-[A-Za-z0-9-]{20,}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,})'

if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  matches="$(git grep -nE "$pattern" -- ':!scripts/check-no-secrets.sh' || true)"
else
  matches="$(rg -n --hidden -g '!scripts/check-no-secrets.sh' -g '!**/.git/**' -g '!**/node_modules/**' -g '!**/.next/**' -g '!**/test-results/**' -g '!**/playwright-report/**' -g '!**/.mypy_cache/**' -g '!**/.pytest_cache/**' -g '!**/.ruff_cache/**' -g '!**/__pycache__/**' -g '!*.tsbuildinfo' "$pattern" . || true)"
fi

if [[ -n "$matches" ]]; then
  printf '%s\n' "$matches"
  echo "Potential secret material found." >&2
  exit 1
fi

unexpected_env="$(find . -type f \( -name '.env' -o -name '.env.*' \) -not -name '.env.example' -not -path '*/node_modules/*' -not -path '*/.next/*' -print)"
if [[ -n "$unexpected_env" ]]; then
  printf '%s\n' "$unexpected_env"
  echo "Unexpected environment file found." >&2
  exit 1
fi

echo "No basic secret patterns detected."
