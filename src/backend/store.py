"""Build and validate the EvidenceStore.

Owner: Aymane. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from models import Claim, Evidence, EvidenceStore


def build_store(claim: Claim, evidences: list[Evidence]) -> EvidenceStore:
    """Add the policy evidence; fraud and consistency start empty."""
    raise NotImplementedError
