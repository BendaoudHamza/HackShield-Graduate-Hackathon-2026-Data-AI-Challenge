"""Arbiter decision, customer letter and ground-truth labels.

A :class:`Decision` is what the blind arbiter must output (also used as the LLM structured
output model). Every statement cites evidence ids; the citation validator then checks them
against the EvidenceStore with :meth:`Decision.unknown_evidence_ids`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from vericlaim.schemas.common import (
    ClauseId,
    CoverageDecision,
    EvidenceId,
    FraudRisk,
    NonEmptyStr,
    RawModel,
    Route,
    StrictModel,
)
from vericlaim.schemas.evidence import EvidenceStore


class Statement(StrictModel):
    """One reasoning step of the decision, backed by at least one evidence."""

    text: NonEmptyStr
    evidence_ids: list[EvidenceId] = Field(min_length=1)


class Decision(StrictModel):
    """Output of the blind arbiter, after or before guardrails."""

    claim_id: NonEmptyStr
    coverage_decision: CoverageDecision
    route: Route
    fraud_risk: FraudRisk
    statements: list[Statement] = Field(min_length=1)
    clause_ids: list[ClauseId] = Field(
        default_factory=list, description="Contract clauses the decision relies on (C-01...)."
    )
    eligible_amount_eur: float | None = Field(
        default=None, ge=0, description="Repair amount minus deductible; only when covered."
    )
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _business_rules(self) -> Decision:
        """Enforce rules that no valid decision may break."""
        if self.route == "automatic" and self.coverage_decision == "undetermined":
            raise ValueError("an 'undetermined' decision cannot be routed 'automatic'")
        if self.eligible_amount_eur is not None and self.coverage_decision != "covered":
            raise ValueError("eligible_amount_eur is only allowed when coverage is 'covered'")
        return self

    @property
    def cited_evidence_ids(self) -> set[str]:
        """All evidence ids cited by any statement."""
        return {eid for s in self.statements for eid in s.evidence_ids}

    def unknown_evidence_ids(self, store: EvidenceStore) -> set[str]:
        """Return cited ids that do not exist in ``store`` (empty set = all citations valid)."""
        return self.cited_evidence_ids - store.ids


class Letter(StrictModel):
    """Draft letter to the policyholder, written from the decision."""

    claim_id: NonEmptyStr
    language: Literal["fr", "en"] = "fr"
    subject: NonEmptyStr
    body: NonEmptyStr
    cited_evidence_ids: list[EvidenceId] = Field(default_factory=list)


class ExpectedResult(RawModel):
    """One ground-truth record of ``data/synthetic-dataset/expected-results.json``."""

    claim_id: str
    coverage_decision: CoverageDecision
    route: Route
    fraud_risk: FraudRisk
    required_citations: list[ClauseId] = Field(default_factory=list)
    eligible_amount_eur: float | None = Field(default=None, ge=0)
