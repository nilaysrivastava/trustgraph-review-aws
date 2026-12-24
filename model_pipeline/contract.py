"""Constants shared by code that must not import numpy (the API and workflow Lambdas)."""

from __future__ import annotations

# Order is part of the model contract: weights are stored per relation.
RELATIONS = ("device", "card", "vpa", "contact", "email", "ip", "beneficiary")
STRONG_RELATIONS = ("device", "card", "vpa", "contact", "email")

# A token used by more accounts than this is infrastructure (carrier NAT, popular biller), not a link between people.
PAIR_LINK_CAP = {"device": 50, "card": 50, "vpa": 50, "contact": 50, "email": 50, "ip": 12, "beneficiary": 25}
