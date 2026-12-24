#!/usr/bin/env python3
"""Regenerate the bundled demo batch from the synthetic world generator."""

from __future__ import annotations

import json
from pathlib import Path

from model_pipeline.synthetic import generate_world

ROOT = Path(__file__).parents[1]
SEED, ACCOUNTS = 163, 125


def main() -> None:
    world = generate_world(SEED, accounts=ACCOUNTS)
    # This world holds an identity ring, a card ring, and an innocent assisted-payment shop that looks like a ring.
    text = json.dumps({"source": "synthetic-demo", "events": world.events[:500]}, indent=1) + "\n"
    for target in ("sample-data/synthetic-payments.json", "frontend/public/synthetic-payments.json"):
        (ROOT / target).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
