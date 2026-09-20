.PHONY: backend-install backend-test backend-compile backend-lint frontend-install frontend-lint frontend-test frontend-build frontend-e2e sam-validate secret-scan check

backend-install:
	python3.12 -m pip install --require-hashes -r backend/requirements-dev.lock

backend-test:
	python3.12 -m pytest

backend-compile:
	python3.12 -m compileall -q backend model_pipeline inference

backend-lint:
	python3.12 -m ruff format --check backend model_pipeline inference scripts
	python3.12 -m ruff check backend model_pipeline inference scripts
	python3.12 -m mypy

frontend-install:
	cd frontend && npm ci

frontend-lint:
	cd frontend && npm run lint && npm run typecheck

frontend-test:
	cd frontend && npm test

frontend-build:
	cd frontend && npm run build

frontend-e2e:
	cd frontend && npm run test:e2e

sam-validate:
	cfn-lint infra/template.yaml
	sam validate --lint --template-file infra/template.yaml

secret-scan:
	./scripts/check-no-secrets.sh

check: backend-compile backend-lint backend-test frontend-lint frontend-test frontend-build sam-validate secret-scan
