"""Domain router. Owner: Achraf (zero-shot model later). The only domain today is auto."""

from __future__ import annotations

from typing import Literal

from models import Claim


def route_domain(claim: Claim) -> Literal["auto"]:
    """Baseline: every claim is an auto claim."""
    return "auto"
