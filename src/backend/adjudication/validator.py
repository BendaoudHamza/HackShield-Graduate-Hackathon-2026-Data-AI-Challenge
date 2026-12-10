"""Reject any decision with an invented citation.

Owner: Aymane. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from pathlib import Path

from models import Decision, EvidenceStore


def validate_decision(decision: Decision, store: EvidenceStore, contract: Path) -> None:
    """Raise errors.CitationInvalid."""
    raise NotImplementedError
