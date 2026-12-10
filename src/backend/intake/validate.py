"""Load, validate and classify a claim.

Owner: Aymane. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from pathlib import Path

from models import Claim, Classification


def load_claim(path: Path, claim_id: str | None = None) -> Claim:
    """Read either starter claim shape. Raise errors.InvalidInput."""
    raise NotImplementedError


def classify(claim: Claim) -> Classification:
    """collision -> collision_damage, mechanical_failure -> mechanical, else other."""
    raise NotImplementedError
