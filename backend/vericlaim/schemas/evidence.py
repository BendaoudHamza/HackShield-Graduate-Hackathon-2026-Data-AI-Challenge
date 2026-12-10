"""EvidenceStore models, mirroring ``contracts/evidence-store.schema.json`` field by field.

The EvidenceStore is the only input of the blind arbiter: every fact the decision may rely on
must be an :class:`Evidence` in it, with a unique ``evidence_id``.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Literal

from pydantic import Field, model_validator

from vericlaim.schemas.common import (
    ConsistencyStatus,
    EvidenceId,
    NonEmptyStr,
    SourceType,
    StrictModel,
)


class Evidence(StrictModel):
    """One atomic, sourced fact extracted by a specialist agent."""

    evidence_id: EvidenceId
    source_type: SourceType
    source_ref: str | None = Field(
        default=None, description="Pointer into the source, e.g. 'claim.json#/incident/date'."
    )
    claim: NonEmptyStr = Field(description="The fact, as one human-readable sentence.")
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(
        default_factory=dict, description="Structured values (amount, zone, clause_id...)."
    )


class FraudAssessment(StrictModel):
    """Fraud block of the EvidenceStore: a score in [0, 1] and readable signals."""

    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)


class ConsistencyAssessment(StrictModel):
    """Consistency block of the EvidenceStore."""

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _issues_explain_status(self) -> ConsistencyAssessment:
        """A non-consistent status must list at least one issue."""
        if self.status != "consistent" and not self.issues:
            raise ValueError(f"status '{self.status}' requires at least one issue")
        return self


class EvidenceStore(StrictModel):
    """All evidences of a claim plus its fraud and consistency assessments."""

    claim_id: NonEmptyStr
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudAssessment
    consistency: ConsistencyAssessment

    @model_validator(mode="after")
    def _unique_ids(self) -> EvidenceStore:
        """Evidence ids must be unique, otherwise a citation would be ambiguous."""
        counts = Counter(e.evidence_id for e in self.evidences)
        duplicates = sorted(eid for eid, n in counts.items() if n > 1)
        if duplicates:
            raise ValueError(f"duplicate evidence_id: {duplicates}")
        return self

    @property
    def ids(self) -> set[str]:
        """Set of all evidence ids in the store."""
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        """Return the evidence with this id, or ``None``."""
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def by_source(self, source_type: SourceType) -> list[Evidence]:
        """Return the evidences of one source type, in insertion order."""
        return [e for e in self.evidences if e.source_type == source_type]

    def to_contract_dict(self) -> dict[str, Any]:
        """Export as a JSON-ready dict conforming to the official schema (``None`` omitted)."""
        return self.model_dump(mode="json", exclude_none=True)
