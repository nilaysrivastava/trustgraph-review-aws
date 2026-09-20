# Three-minute deterministic demo script

## 0:00–0:30 — Problem and boundary

“TrustGraph Review helps an analyst inspect structural signals across synthetic payment events. This is a controlled demonstration, not a production fraud classifier, provider integration, compliance claim, or deployed AWS service.” Show the landing-page synthetic boundary.

## 0:30–1:25 — One working flow

Sign in through the non-production local test seam. Open **New scan**, choose the bundled four-event synthetic fixture, and start the scan. Explain that the backend validates the Pydantic contract, HMAC-tokenizes direct identifiers, persists only sanitized input, builds the account projection and canonical feature tensor, and loads the saved structural model without training. Select a returned node and show its backend score and evidence ID.

## 1:25–2:10 — Evidence and human authority

Open **Cases**, select a generated case, and show the application-preserved recommendation, model version, graph neighborhood, and deterministic evidence. Ask “What does the degree evidence show?” and point to returned evidence IDs. Ask an unsupported location question and show the explicit insufficient-evidence answer. Record a clear or flag decision with a reason, confirm it, and show that the original recommendation remains unchanged beside the new human-decision timeline event.

## 2:10–2:35 — Audit and refresh proof

Refresh the browser to show the decision remains in the local backend state. Open **Audit** and show separate `MODEL_RECOMMENDATION_CREATED` and `HUMAN_DECISION_RECORDED` events.

## 2:35–3:00 — AWS evidence, cost choice, limits, learning

Show the Mermaid/SAM architecture: Cognito, API Gateway, tokenizing Lambda, encrypted S3/DynamoDB, EventBridge, Express workflow, ARM64 inference image, bounded Bedrock, and CloudWatch. Explain the scale-to-zero Lambda choice, capped inference concurrency, on-demand table, retention/lifecycle controls, and that real AWS behavior/cost remains unverified until Prompt 4. Close with the learning: structural evidence can prioritize review, but final authority and reasoning must remain human and separately auditable.
