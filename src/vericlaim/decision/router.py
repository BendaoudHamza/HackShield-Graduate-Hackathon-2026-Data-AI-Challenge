"""Final decision assembly: rules are authoritative, the arbiter supplies narrative.

The rule table determines coverage, routing and eligibility. A language-model proposal
supplies the explanation, citations and confidence only when it agrees with the rules;
otherwise it is replaced and the substitution is recorded. The deterministic core
stays in charge while the blind arbiter remains the narrative layer.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.contracts.decision import ClaimDecision, FraudSignalView, Route
from vericlaim.decision.arbiter import ArbiterProposal
from vericlaim.decision.brief import ArbiterBrief
from vericlaim.decision.rules import evaluate_rules
from vericlaim.fraud.aggregator import FraudAssessment


class DecisionOutcome(BaseModel):
    """A finalized decision plus any override notes."""

    model_config = ConfigDict(extra="forbid")

    decision: ClaimDecision
    notes: list[str] = Field(default_factory=list)


def finalize_decision(
    brief: ArbiterBrief,
    fraud: FraudAssessment,
    proposal: ArbiterProposal | None = None,
    proposal_basis: str = "deterministic_fallback",
    notes: list[str] | None = None,
) -> DecisionOutcome:
    """Combine the rule table with the best available narrative."""
    rule = evaluate_rules(brief)
    recorded: list[str] = list(notes or [])

    agrees = (
        proposal is not None
        and proposal.decision is rule.decision
        and proposal.route is rule.route
    )
    if agrees:
        narrative = proposal
        basis = proposal_basis
    else:
        narrative = rule.as_proposal()
        basis = "deterministic_fallback"
        if proposal is not None:
            recorded.append(
                "Le projet d'arbitrage contredisait les regles de couverture; "
                "la decision deterministe a ete retenue."
            )

    decision = ClaimDecision(
        claim_id=brief.claim_id,
        decision=rule.decision,
        route=rule.route,
        fraud_score=fraud.score,
        fraud_status=fraud.status.value,
        fraud_signals=[
            FraudSignalView(
                signal_id=signal.signal_id,
                weight=signal.weight,
                strength=signal.strength,
                evidence_ids=list(signal.evidence_ids),
                explanation=signal.explanation,
            )
            for signal in fraud.signals
        ],
        eligible_amount_eur=rule.eligible_amount_eur,
        citations=list(narrative.citations),
        confidence=narrative.confidence,
        needs_human_review=rule.route is not Route.AUTOMATIC,
        explanation=narrative.explanation,
        decision_basis=basis,
        policy_id=brief.policy.policy_id if brief.policy is not None else None,
    )
    return DecisionOutcome(decision=decision, notes=recorded)
