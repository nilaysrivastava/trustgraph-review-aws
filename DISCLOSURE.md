# Prior-work disclosure

This file records only information actually provided or created in this repository. Unknown earlier-work details remain explicitly unknown rather than invented.

## Earlier work

- Earlier project name: Abuse-Ring Sentinel
- Earlier repository URL: not provided by the repository owner.
- Earlier work dates: not provided by the repository owner.
- Earlier capabilities: not provided in sufficient detail to enumerate accurately.
- Organizer approval for reuse or hackathon eligibility: pending. The organizers have not yet reviewed or approved this submission.

## Work created for this project

- 2026-09-17 to 2026-09-18 — uncommitted local work — new synthetic model pipeline, backend, SAM infrastructure, analyst frontend, tests, and documentation.
- 2026-09-20 — authorization received to publish and deploy this repository as a public development/demo project. This authorization is not organizer approval and does not establish hackathon eligibility.
- No earlier Git history was imported. Repository history begins with current-date commits created from this independently prepared working tree.

## Reuse statement

This repository must not silently copy earlier source code, datasets, generated outputs, screenshots, metrics, README text, or Git history. If organizers authorize specific reuse, identify every reused item, its origin, licence/ownership, and approval.

This project must not be submitted to the hackathon until the organizers confirm eligibility after reviewing this disclosure.

## AI tools

- Anthropic Claude Code (December 2026): assisted with the version 2 audit and rewrite of the model pipeline, storage adapters, API, infrastructure, tests, frontend changes and documentation, and with the real-data tests.
- OpenAI Codex: assisted with newly authored Phase 1 backend, synthetic model pipeline, SAM infrastructure, tests, and documentation, plus the Phase 2 Next.js analyst frontend, API contract alignment, and frontend tests in this repository. No earlier repository material was supplied or reused.

## Third-party material

- Runtime/development libraries used in Phase 1: boto3, botocore, Pydantic, pytest, Ruff, mypy, PyYAML, and their transitive dependencies under their respective package licences.
- AWS Lambda Python 3.12 public base image is referenced by the inference Dockerfile.
- All Phase 1 data and the shipped model artifacts are generated locally from the new synthetic generator; the application uses no external dataset or model weights.
- 2026-12-24 — methods were separately tested on the public IEEE-CIS Fraud Detection dataset (Kaggle, provided by Vesta). Only the test code and total scores are recorded, in `benchmarks/ieee_cis`. The dataset may not be passed on and is not in this repository, and nothing trained on it is shipped.
- Phase 2 frontend and test dependencies are recorded in `ATTRIBUTIONS.md` and locked in `frontend/package-lock.json`. The visual system, copy, CSS, diagrams, and synthetic browser fixtures were authored for this repository; no external media or prior-project assets were used.
