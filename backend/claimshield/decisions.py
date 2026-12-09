"""Wire contract for cited decisions. Policy applicability is checked by the rules engine."""

from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from .models import EvidenceStore, Identifier, Model, Score, Text


class Financials(Model):
    repair_amount_eur: float | None
    deductible_eur: float | None
    eligible_amount_eur: float | None


class Decision(Model):
    claim_id: Identifier
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: Score | None
    fraud_signals: list[Text]
    confidence: Score | None
    evidence_completeness: Score | None
    needs_human_review: bool
    financials: Financials
    citations: Annotated[list[Text], Field(min_length=1)]
    applicable_clauses: list[Text]
    explanation: Text
    missing_documents: list[Text]
    recommended_actions: list[Text]
    counterfactuals: list[JsonValue]

    @model_validator(mode="after")
    def consistent_route(self) -> Self:
        if self.needs_human_review != (self.route != "automatic"):
            raise ValueError("review flag disagrees with route")
        return self

    def validate_citations(self, store: EvidenceStore) -> None:
        if store.claim_id != self.claim_id:
            raise ValueError("citation_invalid")
        cited = store.resolve(self.citations)
        clauses = set()
        for evidence in cited:
            if evidence.source_type == "contract":
                attrs = evidence.attributes
                clause = attrs.get("clause_id")
                if attrs.get("field") == "policy_clause":
                    value = attrs.get("value")
                    clause = value.get("clause_id") if isinstance(value, dict) else value
                if isinstance(clause, str):
                    clauses.add(clause)
        if not set(self.applicable_clauses) <= clauses or not set(self.fraud_signals) <= set(store.fraud.signals):
            raise ValueError("citation_invalid")
