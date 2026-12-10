"""Fraud aggregation: weighted signals to an explainable review score.

The score is a review prior, never a proof of fraud. It exists to rank claims for
human attention, and the policy's fraud clause (C-04) is explicit that a signal alone
does not establish fraud.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.contracts.claim import Policy
from vericlaim.contracts.evidence import EvidenceStore
from vericlaim.fraud.signals import (
    FraudSignal,
    signal_amount_mismatch,
    signal_backdating,
    signal_report_delay,
    signal_severity_amount_mismatch,
    signal_unverified_circumstances,
)

BASE_SCORE = 0.05
LOW_THRESHOLD = 0.30
HIGH_THRESHOLD = 0.60


class FraudStatus(str, Enum):
    """Whether the fraud assessment is meaningful for the claim."""

    ASSESSABLE = "assessable"
    INSUFFICIENT_DATA = "insufficient_data"
    NOT_APPLICABLE = "not_applicable"


class FraudAssessment(BaseModel):
    """The fraud section of a decision."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0.0, le=1.0)
    status: FraudStatus = FraudStatus.ASSESSABLE
    band: str = "low"
    signals: list[FraudSignal] = Field(default_factory=list)

    @property
    def triggered(self) -> list[FraudSignal]:
        return [signal for signal in self.signals if signal.triggered]

    def summary(self) -> list[str]:
        """Human-readable signal strings for the evidence store."""
        if self.status is FraudStatus.NOT_APPLICABLE:
            return [
                "Sinistre hors garantie: les signaux de fraude ne s'appliquent pas."
            ]
        if self.status is FraudStatus.INSUFFICIENT_DATA:
            return ["Donnees insuffisantes pour evaluer le risque de fraude."]
        triggered = self.triggered
        if not triggered:
            return ["Aucun signal de fraude declenche."]
        return [signal.explanation for signal in triggered]


def band_for(score: float) -> str:
    """Map a score to its review band."""
    if score < LOW_THRESHOLD:
        return "low"
    if score < HIGH_THRESHOLD:
        return "elevated"
    return "high"


def aggregate(signals: list[FraudSignal]) -> tuple[float, str]:
    """Combine weighted signals into a bounded score and its band."""
    total = BASE_SCORE + sum(signal.contribution for signal in signals)
    score = round(min(1.0, total), 4)
    return score, band_for(score)


def assess_fraud(
    store: EvidenceStore,
    policy: Policy | None = None,
) -> FraudAssessment:
    """Assess the fraud risk of a claim from its structured evidence."""
    signals = [
        signal_amount_mismatch(store),
        signal_severity_amount_mismatch(store),
        signal_unverified_circumstances(store),
        signal_backdating(store, policy),
        signal_report_delay(store),
    ]
    score, band = aggregate(signals)
    return FraudAssessment(score=score, band=band, signals=signals)
