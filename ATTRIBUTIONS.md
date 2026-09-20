# Attributions

This repository does not contain imported images, fonts, logos, testimonials, datasets, model weights, HTML, prose, metrics, or generated outputs from an earlier project or a supplied reference archive. The frontend visual system, CSS, copy, network diagram, AWS diagram, and deterministic browser fixtures were authored for this repository. It uses system fonts and original CSS/SVG markup; there are no external media assets.

## Frontend runtime dependencies

- Next.js, React, and React DOM — MIT licences.
- AWS Amplify — Apache-2.0 licence; used for supported Amazon Cognito session and token APIs.
- Zod — MIT licence; used for strict runtime API and upload validation.
- Lucide React — ISC licence; used for interface icons. No fabricated brand logos are included.

## Frontend development and test dependencies

- TypeScript, ESLint, eslint-config-next, PostCSS, and Tailwind CSS packages — used for compilation and static checks. The current interface is implemented with original CSS and does not use copied Tailwind templates.
- Vitest, Vite React plugin, jsdom, and Testing Library packages — used for unit and component tests.
- Playwright and axe-core for Playwright — used for deterministic browser and accessibility tests. The locally downloaded Playwright Chromium binary is a development tool and is not committed as an application asset.
- Node type packages — development-only type declarations.

Exact versions and the complete transitive dependency graph are recorded in `frontend/package-lock.json`. Each package remains under its upstream licence. ESLint remains on the latest compatible 9.x line because the installed Next.js React lint plugin is not yet compatible with ESLint 10; the lock audits with no known npm advisory.

## Backend and infrastructure dependencies

- boto3, botocore, Pydantic, pytest, Ruff, mypy, PyYAML, pip-tools, and pip-audit under their respective upstream licences. Production and development resolution is hash-locked in `backend/requirements.lock` and `backend/requirements-dev.lock`.
- AWS Lambda Python 3.12 public base image, pinned by digest in the inference Dockerfile.
- AWS SAM CLI, cfn-lint, Gitleaks, npm audit, and pip-audit are validation tools; they are not shipped in the application runtime.

All demonstration data and model artifacts are generated locally from synthetic repository code and reserved example identifiers/IP ranges. No external dataset or pretrained model weights are used.
