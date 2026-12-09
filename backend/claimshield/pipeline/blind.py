"""Pure arbitration boundary. This module has no storage, model, retrieval or adapter dependencies."""

from decimal import Decimal
from typing import Literal

from ..decisions import Decision, Financials
from ..models import EvidenceStore, Model


class CoverageFinding(Model):
    decision: Literal["covered", "not_covered", "undetermined"]
    reason: str
    citations: list[str]
    applicable_clauses: list[str]
    missing: list[str]
    calculation: dict[str, Decimal | None]


class DecisionStore(EvidenceStore):
    coverage_finding: CoverageFinding
    risk_band: Literal["unassessed", "low", "elevated", "high"]
    risk_status: Literal["assessed", "partial", "unassessed"]
    requirements: dict[str, list[str]]
    unreliable_assets: list[str]
    investigation_actions: list[str]


RECEIPT = "ev-processing-intake"
ACTIONS = {
    "policy_id": "Verify the applicable policy identifier and schedule.",
    "policy_clause": "Obtain and verify the applicable policy wording.",
    "incident_date": "Obtain a dated incident record.",
    "incident_type": "Verify the event type from an independent record.",
    "incident_description": "Request a description of the accident.",
    "vehicle_damage": "Request a damage inspection or supporting photographs.",
    "repair_amount_eur": "Request an itemized repair estimate.",
    "applicable_policy": "Obtain the applicable policy schedule and contract.",
}


def arbitrate(store: DecisionStore) -> Decision:
    # Revalidate even on an in-process handoff; model_copy can bypass Pydantic validators.
    store = DecisionStore.model_validate(store.model_dump())
    cov = store.coverage_finding
    refs = list(dict.fromkeys([RECEIPT, *cov.citations]))
    details = store.fraud.signal_details or []
    for signal in details:
        refs.extend(signal.evidence_ids)
    for support in store.requirements.values():
        refs.extend(support)
    refs = list(dict.fromkeys(refs))
    store.resolve(refs)
    if not store.requirements:
        raise ValueError("missing_requirement_audit")
    for ids in store.requirements.values():
        if ids:
            store.resolve(ids)
    missing = list(
        dict.fromkeys([k for k, v in store.requirements.items() if not v] + cov.missing)
    )
    completeness = round(
        sum(bool(ids) for ids in store.requirements.values()) / len(store.requirements),
        4,
    )
    decision, route, reason = cov.decision, "automatic", cov.reason
    actions = [ACTIONS[k] for k in missing if k in ACTIONS]
    if store.risk_band in {"elevated", "high"}:
        decision, route = "undetermined", "fraud_review"
        reason = (
            "Cited indicators require investigation before settlement. " + cov.reason
        )
        actions.extend(store.investigation_actions)
    elif (
        cov.decision == "undetermined"
        or missing
        or store.unreliable_assets
        or store.consistency.status != "consistent"
        or store.risk_status != "assessed"
    ):
        decision, route = "undetermined", "human_review"
        reason = "The available evidence requires human review. " + cov.reason
    if store.unreliable_assets:
        actions.append(
            "Obtain a readable source for each unsuccessful or partial extraction."
        )
    if store.consistency.status == "inconsistent":
        actions.append(
            "Reconcile the conflicting observations with independent records."
        )
    if store.risk_status != "assessed":
        actions.append("Complete the outstanding investigation checks.")
    if route != "automatic" and not actions:
        actions.append(
            "Have a reviewer verify the cited policy conditions and source records."
        )
    confidence = completeness
    for unresolved in (
        bool(store.unreliable_assets),
        store.consistency.status != "consistent",
        store.risk_status != "assessed",
        cov.decision == "undetermined",
    ):
        if unresolved:
            confidence *= 0.75
    if route == "fraud_review":
        confidence *= 0.75
    calc = cov.calculation if decision == "covered" else {}
    result = Decision(
        claim_id=store.claim_id,
        decision=decision,
        route=route,
        fraud_score=None if store.risk_band == "unassessed" else store.fraud.score,
        fraud_signals=store.fraud.signals,
        confidence=round(confidence, 4),
        evidence_completeness=completeness,
        needs_human_review=route != "automatic",
        financials=Financials(
            **{name: calc.get(name) for name in Financials.model_fields}
        ),
        citations=refs,
        applicable_clauses=cov.applicable_clauses,
        explanation=reason,
        missing_documents=missing,
        recommended_actions=list(dict.fromkeys(actions)),
        counterfactuals=[
            {
                "verification": a,
                "effect": "Reassess the affected finding once independently verified.",
            }
            for a in dict.fromkeys(actions)
        ]
        if route != "automatic"
        else [],
    )
    result.validate_citations(store)
    return result


def audit_decision(store: DecisionStore, result: Decision):
    """Verify the complete assertion set, including routing, wording and financials."""
    result.validate_citations(store)
    if result != arbitrate(store):
        raise ValueError("unsupported_decision")
