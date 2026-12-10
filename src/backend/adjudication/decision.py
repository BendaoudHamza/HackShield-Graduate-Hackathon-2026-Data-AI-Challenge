"""Turn a validated decision into the final result.

Owner: Aymane. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from models import Decision, EvidenceStore, Finding, Result


def build_result(store: EvidenceStore, findings: list[Finding], decision: Decision) -> Result:
    """Add the review packet for routed claims."""
    raise NotImplementedError
