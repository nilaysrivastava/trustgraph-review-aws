.PHONY: help install dev check python-check python-test frontend-check frontend-e2e infra-check train build-HealthFunction build-ApiFunction build-WorkflowFunction build-InferenceFunction

PYTHON ?= python3.12

help:
	@echo "make install | dev | check | frontend-e2e | train"

install:
	$(PYTHON) -m pip install --require-hashes -r backend/requirements-dev.lock
	cd frontend && npm ci

dev: ## API on :3001 and web app on :3100, in-memory storage, any email and password
	./scripts/dev.sh

check: python-check python-test frontend-check infra-check

python-check:
	$(PYTHON) -m ruff format --check backend model_pipeline inference scripts benchmarks
	$(PYTHON) -m ruff check backend model_pipeline inference scripts benchmarks
	$(PYTHON) -m mypy

python-test:
	$(PYTHON) -m pytest -q --cov --cov-report=term-missing:skip-covered

frontend-check:
	cd frontend && npm run lint && npm run typecheck && npm test && npm run build

frontend-e2e:
	cd frontend && npm run test:e2e

infra-check:
	cfn-lint infra/*.yaml
	sam validate --lint --template-file infra/template.yaml
	./scripts/check-no-secrets.sh

train: ## needs model_pipeline/requirements-train.txt; about four minutes
	$(PYTHON) -m model_pipeline.train --holdouts

# SAM calls these. Only runtime code and locked ARM64 wheels go into each package, not the whole repository.
WHEELS = $(PYTHON) -m pip install --quiet --disable-pip-version-check --require-hashes --only-binary=:all: --implementation cp \
	--python-version 3.12 --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 --target "$(ARTIFACTS_DIR)"

build-HealthFunction build-ApiFunction build-WorkflowFunction:
	mkdir -p "$(ARTIFACTS_DIR)/model_pipeline"
	cp -R backend "$(ARTIFACTS_DIR)/backend"
	rm -rf "$(ARTIFACTS_DIR)/backend/tests"
	cp model_pipeline/__init__.py model_pipeline/contract.py "$(ARTIFACTS_DIR)/model_pipeline/"
	$(WHEELS) -r backend/requirements.lock

build-InferenceFunction: ## the same code plus numpy, the model and what serves it; training code stays out
	mkdir -p "$(ARTIFACTS_DIR)/inference"
	cp -R backend model_pipeline "$(ARTIFACTS_DIR)/"
	rm -rf "$(ARTIFACTS_DIR)/backend/tests" "$(ARTIFACTS_DIR)/model_pipeline/tests" "$(ARTIFACTS_DIR)/model_pipeline/train.py"
	cp inference/__init__.py inference/app.py "$(ARTIFACTS_DIR)/inference/"
	$(WHEELS) -r inference/requirements.lock
