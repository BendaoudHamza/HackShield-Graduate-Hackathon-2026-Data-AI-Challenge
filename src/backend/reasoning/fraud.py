"""Explainable fraud score from the findings. Weights: config/fraud.json.

Owner: Achraf. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from models import EvidenceStore, Finding, Fraud


def score_fraud(store: EvidenceStore, findings: list[Finding]) -> Fraud:
    """Same input, same score. Never recompute findings."""
    raise NotImplementedError
