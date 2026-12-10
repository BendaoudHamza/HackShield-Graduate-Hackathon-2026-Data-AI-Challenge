"""Structured findings of the consistency and fraud agents.

The official EvidenceStore stores consistency issues and fraud signals as plain strings. These
models keep the structured version (code, severity/weight, cited evidence ids) for the API,
the frontend and the evaluation; ``as_text()`` renders the string stored in the EvidenceStore.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from vericlaim.schemas.common import EvidenceId, NonEmptyStr, StrictModel

Severity = Literal["minor", "major"]
"""``major`` contradictions make the claim ``inconsistent``; ``minor`` ones ``ambiguous``."""


class Contradiction(StrictModel):
    """A disagreement between evidences (or an evidence that does not fit the claim)."""

    code: NonEmptyStr = Field(description="Stable identifier, e.g. 'amount_mismatch'.")
    severity: Severity
    message: NonEmptyStr
    evidence_ids: list[EvidenceId] = Field(min_length=1)

    def as_text(self) -> str:
        """String stored in ``EvidenceStore.consistency.issues``."""
        return f"[{', '.join(self.evidence_ids)}] {self.message}"


class FraudSignal(StrictModel):
    """One explainable fraud indicator. A signal is never proof of fraud (clause C-04)."""

    code: NonEmptyStr = Field(description="Stable identifier, e.g. 'estimate_before_incident'.")
    weight: float = Field(gt=0, le=1, description="Contribution to the noisy-OR score.")
    message: NonEmptyStr
    evidence_ids: list[EvidenceId] = Field(min_length=1)

    def as_text(self) -> str:
        """String stored in ``EvidenceStore.fraud.signals``."""
        return f"{self.message} (weight {self.weight:.2f}) [{', '.join(self.evidence_ids)}]"
