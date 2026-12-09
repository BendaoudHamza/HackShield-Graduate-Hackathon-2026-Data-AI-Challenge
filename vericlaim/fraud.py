"""Fraud-risk aggregator: weighted, explainable risk indicators (never proof).

Score = sum of the weights of the indicators found, capped at 1.0 (design section 7):
0.35 estimate dated before the incident, 0.30 declared amount > 1.5 x estimate,
0.20 severity words vs a single moderate damage zone, 0.15 collision with no visible damage,
0.10 incident within 30 days of the policy start, 0.10 declared more than 30 days late.
Labels: <0.25 low, 0.25-0.50 medium, >=0.50 high, "unknown" when required evidence is missing.
Wording is deliberately neutral: every description is a "risk indicator".
"""

from pydantic import BaseModel, Field

from vericlaim.evidence import validate_store
from vericlaim.facts import (
    detect_findings,
    extract_facts,
    format_signal,
    missing_required_evidence,
    risk_label,
)
from vericlaim.models import EvidenceStore, FraudAssessment, FraudRisk, FraudSignal

WEIGHTS: dict[str, float] = {
    "estimate_before_incident": 0.35,
    "amount_gap": 0.30,
    "severity_mismatch": 0.20,
    "collision_no_visible_damage": 0.15,
    "early_incident": 0.10,
    "late_declaration": 0.10,
}


class FraudResult(BaseModel):
    """Score, label and structured signals for one claim."""

    score: float = Field(ge=0, le=1)
    risk: FraudRisk
    signals: list[FraudSignal] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)

    def to_assessment(self) -> FraudAssessment:
        """The schema form written into the EvidenceStore (signals as strings)."""
        return FraudAssessment(score=self.score, signals=[format_signal(s) for s in self.signals])


def assess(store: EvidenceStore) -> FraudResult:
    """Compute the fraud-risk score and signals from the store (does not modify it)."""
    facts = extract_facts(store)
    signals = [
        FraudSignal(
            name=f.code,
            weight=WEIGHTS[f.code],
            evidence_ids=list(f.evidence_ids),
            description=f"Risk indicator: {f.description}",
        )
        for f in detect_findings(facts)
        if f.code in WEIGHTS
    ]
    score = round(min(1.0, sum(s.weight for s in signals)), 2)
    missing = missing_required_evidence(facts)
    return FraudResult(
        score=score, risk=risk_label(score, bool(missing)), signals=signals, missing_evidence=missing
    )


def apply_fraud(store: EvidenceStore, result: FraudResult | None = None) -> EvidenceStore:
    """Return a copy of the store with `fraud` written in, re-validated against the schema."""
    result = result or assess(store)
    updated = store.model_copy(update={"fraud": result.to_assessment()})
    validate_store(updated)
    return updated
