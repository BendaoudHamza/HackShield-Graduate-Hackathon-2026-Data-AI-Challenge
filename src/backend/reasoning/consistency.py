"""The single place where contradictions and missing evidence are found.

Owner: Achraf. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from models import Classification, Consistency, EvidenceStore, Finding


def run_checks(store: EvidenceStore, classification: Classification) -> list[Finding]:
    """Compare the evidence records."""
    raise NotImplementedError


def summarize(findings: list[Finding]) -> Consistency:
    """Contradiction -> inconsistent; other finding -> ambiguous."""
    raise NotImplementedError
