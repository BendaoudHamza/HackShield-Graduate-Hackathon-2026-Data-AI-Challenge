"""Fraud agent: explainable fraud score from weighted signals (rules, no ML, no LLM).

There is no labelled fraud data in the kit, so the score is a transparent rule-based model:

* each signal has a weight in (0, 1] and cites the evidences it comes from;
* signals combine with a **noisy-OR**: ``score = 1 - prod(1 - weight)``. Independent weak
  signals add up, a single weak signal stays low, and the score never exceeds 1;
* risk levels: ``high`` >= 0.6, ``medium`` >= 0.3, else ``low``; ``unknown`` when no repair
  estimate is available to cross-check the claim and no signal reaches 0.3.

A high score routes the claim to ``fraud_review``. It is **never** presented as proof of fraud
(clause C-04: "a fraud signal is not, by itself, proof of fraud").
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from pydantic import Field

from vericlaim.agents.consistency import (
    INCIDENT_DATE,
    INCIDENT_DESCRIPTION,
    ConsistencyResult,
    mentions,
)
from vericlaim.agents.evidence_index import EvidenceIndex
from vericlaim.schemas import (
    AgentOutput,
    Evidence,
    FraudAssessment,
    FraudRisk,
    FraudSignal,
    StrictModel,
)

AGENT = "agent.fraud"

HIGH_THRESHOLD = 0.6
MEDIUM_THRESHOLD = 0.3

#: Weight of the signal derived from each contradiction code (by severity).
CONTRADICTION_WEIGHTS: dict[str, dict[str, float]] = {
    "amount_mismatch": {"major": 0.45, "minor": 0.15},
    "estimate_before_incident": {"major": 0.45, "minor": 0.2},
    "declared_before_incident": {"major": 0.45, "minor": 0.2},
    "late_declaration": {"major": 0.2, "minor": 0.1},
    "estimate_unrelated": {"major": 0.3, "minor": 0.15},
    "no_visible_damage": {"major": 0.35, "minor": 0.2},
}

#: Vague or hedged wording in the incident description (accent-free).
VAGUE_TERMS = (
    "alleged", "allegedly", "overnight", "unknown circumstances", "not sure", "presume",
    "pendant la nuit", "circonstances inconnues", "ne sait pas",
)  # fmt: skip
VAGUE_WEIGHT = 0.1

#: An incident this soon after the policy start is a classic (weak) indicator.
RECENT_POLICY_DAYS = 15
RECENT_POLICY_WEIGHT = 0.2


class FraudResult(StrictModel):
    """Fraud block for the EvidenceStore plus the structured signals and risk level."""

    assessment: FraudAssessment
    risk: FraudRisk
    signals: list[FraudSignal] = Field(default_factory=list)
    output: AgentOutput = Field(default_factory=lambda: AgentOutput(agent=AGENT))


def noisy_or(weights: Iterable[float]) -> float:
    """Combine independent signal weights: ``1 - prod(1 - w)``."""
    return 1.0 - math.prod(1.0 - w for w in weights)


def risk_level(score: float, can_cross_check: bool) -> FraudRisk:
    """Map a score to a risk level (``unknown`` when nothing could be cross-checked)."""
    if score >= HIGH_THRESHOLD:
        return "high"
    if score >= MEDIUM_THRESHOLD:
        return "medium"
    return "low" if can_cross_check else "unknown"


def _contradiction_signals(consistency: ConsistencyResult) -> list[FraudSignal]:
    signals = []
    for c in consistency.contradictions:
        # Codes without weights (e.g. amount_under_declared) are not fraud indicators.
        weight = CONTRADICTION_WEIGHTS.get(c.code, {}).get(c.severity)
        if weight:
            signals.append(
                FraudSignal(
                    code=c.code,
                    weight=weight,
                    message=f"Signal: {c.message}",
                    evidence_ids=c.evidence_ids,
                )
            )
    return signals


def _own_signals(index: EvidenceIndex) -> list[FraudSignal]:
    signals = []
    description = str(index.attr(INCIDENT_DESCRIPTION, "description") or "")
    if description and mentions(description, VAGUE_TERMS):
        signals.append(
            FraudSignal(
                code="vague_circumstances",
                weight=VAGUE_WEIGHT,
                message="Signal: the incident description uses vague or hedged wording.",
                evidence_ids=[INCIDENT_DESCRIPTION],
            )
        )
    start = index.date("ev-policy-period", "effective_from")
    incident = index.date(INCIDENT_DATE, "incident_date")
    if start and incident and 0 <= (incident - start).days < RECENT_POLICY_DAYS:
        signals.append(
            FraudSignal(
                code="recent_policy",
                weight=RECENT_POLICY_WEIGHT,
                message=(
                    f"Signal: the incident occurred {(incident - start).days} day(s) after the "
                    "policy start."
                ),
                evidence_ids=["ev-policy-period", INCIDENT_DATE],
            )
        )
    return signals


async def run_fraud_agent(
    evidences: Iterable[Evidence], consistency: ConsistencyResult
) -> FraudResult:
    """Score the fraud risk of a claim from its evidences and consistency findings."""
    index = EvidenceIndex(evidences)
    signals = _contradiction_signals(consistency) + _own_signals(index)
    score = round(noisy_or(s.weight for s in signals), 4)
    can_cross_check = "ev-form-missing-repair-estimate" not in index
    return FraudResult(
        assessment=FraudAssessment(score=score, signals=[s.as_text() for s in signals]),
        risk=risk_level(score, can_cross_check),
        signals=signals,
        output=AgentOutput(agent=AGENT),
    )
