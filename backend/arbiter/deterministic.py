"""Blind deterministic arbiter operating only on validated evidence."""

from __future__ import annotations

from decimal import Decimal

from backend.evidence.models import ArbiterInput, Decision, DecisionAssertion, DecisionResult, DecisionRoute, SourceType


class DeterministicBlindArbiter:
    async def decide(self, arbiter_input: ArbiterInput) -> DecisionResult:
        return self.decide_sync(arbiter_input)

    def decide_sync(self, arbiter_input: ArbiterInput) -> DecisionResult:
        store = arbiter_input.evidence_store
        clauses = {
            str(item.attributes["clause_id"]): item
            for item in store.evidences
            if item.source_type is SourceType.CONTRACT and "clause_id" in item.attributes
        }
        if "C-03" in clauses:
            decision, route = Decision.UNDETERMINED, DecisionRoute.HUMAN_REVIEW
        elif "C-02" in clauses:
            decision = Decision.NOT_COVERED
            route = DecisionRoute.FRAUD_REVIEW if "C-04" in clauses else DecisionRoute.AUTOMATIC
        elif "C-04" in clauses:
            decision, route = Decision.UNDETERMINED, DecisionRoute.FRAUD_REVIEW
        elif "C-01" in clauses and clauses["C-01"].attributes.get("coverage_applicable") is False:
            decision, route = Decision.NOT_COVERED, DecisionRoute.AUTOMATIC
        elif {"C-01", "C-05"} <= set(clauses):
            decision, route = Decision.COVERED, DecisionRoute.AUTOMATIC
        else:
            decision, route = Decision.UNDETERMINED, DecisionRoute.HUMAN_REVIEW

        eligible: float | None = None
        if decision is Decision.COVERED:
            estimate = next((Decimal(str(item.attributes["amount_eur"])) for item in store.evidences if item.evidence_id == "ev-pdf-estimate-amount" and "amount_eur" in item.attributes), None)
            deductible = Decimal(str(clauses["C-05"].attributes.get("deductible_eur", 0)))
            eligible = float(max(Decimal("0"), estimate - deductible)) if estimate is not None else None

        evidence_ids = [item.evidence_id for item in store.evidences if item.source_type is not SourceType.CONTRACT][:2]
        clause_ids = list(clauses)
        return DecisionResult(
            claim_id=store.claim_id,
            decision=decision,
            route=route,
            fraud_score=None if "C-03" in clauses else store.fraud.score,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=eligible,
            citations=[*evidence_ids, *clause_ids],
            confidence=0.95 if route is DecisionRoute.AUTOMATIC else 0.75,
            needs_human_review=route is not DecisionRoute.AUTOMATIC,
            explanation="Décision déterministe fondée uniquement sur les preuves validées et les clauses contractuelles citées.",
            assertions=[DecisionAssertion(assertion_id="assert-coverage-route", text="Conclusion de couverture et de routage.", evidence_ids=evidence_ids, clause_ids=clause_ids)],
        )


__all__ = ["DeterministicBlindArbiter"]
