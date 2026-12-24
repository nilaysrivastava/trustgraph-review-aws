# Product specification

## Working name

TrustGraph Review

## Problem

Individually ordinary payment events can form suspicious networks through shared identifiers and repeated relationships. Analysts need a usable workflow for inspecting structural signals without allowing a model or language model to make the final adverse decision.

## Product boundary

This is a synthetic-data demonstration and investigation workflow. It is not a payment processor, automatic account-freezing system, production fraud detector, regulatory-compliance certification, or accuracy claim about real customers.

## Primary user

A risk analyst reviewing system-generated cases.

## Required workflow

1. Sign in.
2. Start a scan using bundled synthetic events or a validated JSON upload.
3. Observe asynchronous processing status.
4. Inspect a server-produced network and risk cases.
5. Review measured evidence and similar resolved precedents.
6. Ask an evidence-bounded assistant a question.
7. Record a human flag/clear decision with a mandatory reason.
8. Verify separate recommendation and decision records in the audit view, including decisions overturned by a second reviewer.

## Required screens

- Landing
- Login
- Dashboard
- New scan and graph explorer
- Case queue
- Case detail and decision
- Audit ledger
- AWS architecture

## Non-negotiable truth rules

- No hard-coded operational metrics.
- No scripted chat answers presented as Bedrock output.
- No client-side risk decisions presented as backend inference.
- Synthetic, offline, and deployed results must be labelled separately.
- The language model narrates evidence; it never decides risk.

