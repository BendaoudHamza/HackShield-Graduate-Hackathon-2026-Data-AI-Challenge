"""EvidenceStore: the typed boundary between specialists and downstream agents.

``EvidenceStore.model_dump(mode="json")`` validates against the official
contracts/evidence-store.schema.json (extra fields are allowed by that schema).
The arbiter receives only this object - never raw files (docs/DECISIONS.md D-04).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .common import (
    CLAUSE_ID_PATTERN,
    EVIDENCE_ID_PATTERN,
    ErrorState,
    ExtractionMethod,
    FraudRisk,
    SourceType,
    StageStatus,
)


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    source_ref: str = Field(description="Pointer into the source, e.g. 'claim.json#/incident/date'.")
    claim: str = Field(description="Human-readable statement this evidence supports.")
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)
    produced_by: str = Field(description="Agent name and version, e.g. 'document_agent@0.1'.")
    method: ExtractionMethod


class FraudSignal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signal_id: str = Field(description="Stable signal name, e.g. 'quote_predates_incident'.")
    description: str
    weight: float = Field(ge=0, le=1)
    strength: float = Field(ge=0, le=1, description="How strongly the signal fired (0 = not at all).")
    contribution: float = Field(ge=0, le=1, description="weight * strength, combined with noisy-OR.")
    evidence_ids: list[str] = Field(min_length=1)
    clause_ids: list[str] = Field(default_factory=list)


class FraudAssessment(BaseModel):
    """``score`` and ``signals`` are the official schema fields; the rest is our extension."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list, description="One readable line per fired signal.")
    risk_level: FraudRisk = "unknown"
    assessable: bool = Field(default=True, description="False when key evidence is missing (risk = unknown).")
    signal_details: list[FraudSignal] = Field(default_factory=list)
    thresholds: dict[str, float] = Field(default_factory=dict)


IssueKind = Literal[
    "temporal", "amount", "zone", "severity", "relevance", "missing", "coverage", "quality", "injection"
]


class ConsistencyIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_id: str
    kind: IssueKind
    materiality: Literal["minor", "material"]
    description: str
    evidence_ids: list[str] = Field(min_length=1)


class ConsistencyReport(BaseModel):
    """``status`` and ``issues`` are the official schema fields; ``issue_details`` is our extension."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["consistent", "ambiguous", "inconsistent"] = "consistent"
    issues: list[str] = Field(default_factory=list)
    issue_details: list[ConsistencyIssue] = Field(default_factory=list)


class StageResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str
    status: StageStatus
    error_state: ErrorState | None = None
    message: str = ""
    attachment_id: str | None = None
    duration_ms: float = 0.0
    retries: int = 0


class EvidenceStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudAssessment = Field(default_factory=lambda: FraudAssessment(score=0.0))
    consistency: ConsistencyReport = Field(default_factory=ConsistencyReport)
    stage_results: list[StageResult] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> EvidenceStore:
        ids = [e.evidence_id for e in self.evidences]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"duplicate evidence_id(s): {sorted(dupes)}")
        return self

    # --- helpers -------------------------------------------------------
    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def add(self, evidence: Evidence) -> Evidence:
        if evidence.evidence_id in self.ids():
            raise ValueError(f"duplicate evidence_id: {evidence.evidence_id}")
        self.evidences.append(evidence)
        return evidence

    def by_source(self, source_type: SourceType) -> list[Evidence]:
        return [e for e in self.evidences if e.source_type == source_type]

    def clause_ids(self) -> set[str]:
        """Clause ids retrieved into the store as ``ev-contract-*`` evidence."""
        import re

        return {
            str(e.attributes["clause_id"])
            for e in self.evidences
            if e.source_type == "contract"
            and re.match(CLAUSE_ID_PATTERN, str(e.attributes.get("clause_id", "")))
        }
