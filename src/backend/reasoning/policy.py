"""Find the policy clauses that apply.

Owner: Achraf. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from pathlib import Path

from models import ClauseHit, EvidenceStore, Finding


def retrieve_clauses(
    store: EvidenceStore, findings: list[Finding], contract: Path
) -> list[ClauseHit]:
    """Rule-required clauses plus BM25 supporting hits."""
    raise NotImplementedError
