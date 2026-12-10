"""The blind arbiter: it never opens a file from the claim.

Owner: Aymane. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from models import Classification, ClauseHit, Decision, EvidenceStore, Finding, Fraud


def adjudicate(
    store: EvidenceStore,
    classification: Classification,
    findings: list[Finding],
    clauses: list[ClauseHit],
    fraud: Fraud,
) -> Decision:
    """First matching rule wins."""
    raise NotImplementedError
