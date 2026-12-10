"""Compact decision summary in the format of ``RESULTS_EXPECTATIONS.md``.

``results/example-decision.json`` is one :class:`DecisionSummary`. Field names follow the
organizers' example; we add ``fraud_risk``, ``clause_ids``, ``error_states`` and ``trace_id``
so the summary can be audited against the full result.
"""

from __future__ import annotations

from pydantic import Field

from vericlaim.schemas import (
    ClaimResult,
    CoverageDecision,
    ErrorState,
    FraudRisk,
    Route,
    StrictModel,
)
from vericlaim.schemas.common import NonEmptyStr


class DecisionSummary(StrictModel):
    """One claim, one line of evidence-backed outcome."""

    claim_id: NonEmptyStr
    decision: CoverageDecision = Field(description="covered / not_covered / undetermined.")
    route: Route
    fraud_score: float | None = Field(default=None, ge=0, le=1)
    fraud_risk: FraudRisk | None = None
    fraud_signals: list[str] = Field(
        default_factory=list, description="Readable signals; never presented as proof of fraud."
    )
    eligible_amount_eur: float | None = Field(default=None, ge=0)
    citations: list[str] = Field(
        default_factory=list, description="Cited evidence ids, then the contract clauses."
    )
    clause_ids: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)
    needs_human_review: bool = Field(description="True for any route other than automatic.")
    explanation: str
    error_states: list[ErrorState] = Field(default_factory=list)
    trace_id: NonEmptyStr


def summarize(result: ClaimResult) -> DecisionSummary:
    """Build the summary of a pipeline result (also for rejected claims)."""
    decision = result.decision
    store = result.evidence_store
    errors = list(dict.fromkeys(e.state for e in result.errors))
    if decision is None:
        reasons = "; ".join(e.message for e in result.errors) or "no decision produced"
        return DecisionSummary(
            claim_id=result.claim_id,
            decision="undetermined",
            route="human_review",
            needs_human_review=True,
            explanation=f"Claim not decided automatically: {reasons}.",
            error_states=errors,
            trace_id=result.trace.trace_id,
        )
    cited = list(dict.fromkeys(i for s in decision.statements for i in s.evidence_ids))
    signals = [s.message for s in result.fraud_signals] or (store.fraud.signals if store else [])
    return DecisionSummary(
        claim_id=result.claim_id,
        decision=decision.coverage_decision,
        route=decision.route,
        fraud_score=round(store.fraud.score, 2) if store else None,
        fraud_risk=decision.fraud_risk,
        fraud_signals=signals,
        eligible_amount_eur=decision.eligible_amount_eur,
        citations=cited + decision.clause_ids,
        clause_ids=decision.clause_ids,
        confidence=round(decision.confidence, 2),
        needs_human_review=decision.route != "automatic",
        explanation=" ".join(s.text for s in decision.statements),
        error_states=errors,
        trace_id=result.trace.trace_id,
    )
