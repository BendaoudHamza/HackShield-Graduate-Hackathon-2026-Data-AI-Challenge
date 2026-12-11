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
    signal_zone_mismatch,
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


_INCIDENT_COVERAGE = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass": "glass",
}


def _incident_type(store: EvidenceStore) -> str:
    return str(
        store.attribute("ev-form-incident-type", "incident_type") or ""
    ).lower()


def incident_covered(store: EvidenceStore, policy: Policy | None) -> bool:
    """Whether the declared incident type falls inside the policy's coverage."""
    incident_type = _incident_type(store)
    if not incident_type:
        return True
    coverage: list[str] = []
    if policy is not None:
        coverage = list(policy.coverage)
    else:
        raw = store.attribute("ev-policy-coverage", "coverage")
        if isinstance(raw, list):
            coverage = [str(item) for item in raw]
    if not coverage:
        return True
    expected = _INCIDENT_COVERAGE.get(incident_type, incident_type)
    return expected in coverage


def _has_estimate(store: EvidenceStore) -> bool:
    return any(
        entry.evidence_id.startswith("ev-pdf-estimate-")
        for entry in store.evidences
    )


def assess_fraud(
    store: EvidenceStore,
    policy: Policy | None = None,
) -> FraudAssessment:
    """Assess the fraud risk of a claim from its structured evidence.

    Signals only apply to covered incident types: for a claim outside the policy's
    scope the payout question is settled by coverage, and a fraud score would be
    meaningless. A covered collision claim without a repair estimate is assessed as
    insufficient data — missing evidence is a review matter, not a fraud conclusion.
    """
    if not incident_covered(store, policy):
        return FraudAssessment(
            score=BASE_SCORE,
            status=FraudStatus.NOT_APPLICABLE,
            band="low",
            signals=[],
        )

    signals = [
        signal_amount_mismatch(store),
        signal_severity_amount_mismatch(store),
        signal_unverified_circumstances(store),
        signal_backdating(store, policy),
        signal_report_delay(store),
        signal_zone_mismatch(store),
    ]
    score, band = aggregate(signals)

    is_collision = _incident_type(store) == "collision"
    if is_collision and not _has_estimate(store):
        return FraudAssessment(
            score=score,
            status=FraudStatus.INSUFFICIENT_DATA,
            band="unknown",
            signals=signals,
        )
    return FraudAssessment(score=score, band=band, signals=signals)
