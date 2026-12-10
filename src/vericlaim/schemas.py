"""Typed Pydantic data contracts for VeriClaim, aligned with contracts/evidence-store.schema.json."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal

import jsonschema
from pydantic import BaseModel, Field, field_validator


class ErrorState(str, Enum):
    """Explicit failure and escalation states defined in ARCHITECTURE.md."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


class EvidenceItem(BaseModel):
    """Single structured evidence item stored in the EvidenceStore."""

    evidence_id: str = Field(..., pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str = ""
    claim: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudSummary(BaseModel):
    """Explainable fraud risk summary inside EvidenceStore."""

    score: float = Field(..., ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class ConsistencySummary(BaseModel):
    """Cross-modal consistency audit result inside EvidenceStore."""

    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """Strict typed boundary between specialist agents and the blind arbiter."""

    claim_id: str = Field(..., min_length=1)
    domain: Literal["auto"] = "auto"
    evidences: list[EvidenceItem] = Field(default_factory=list)
    fraud: FraudSummary = Field(default_factory=lambda: FraudSummary(score=0.0, signals=[]))
    consistency: ConsistencySummary = Field(
        default_factory=lambda: ConsistencySummary(status="consistent", issues=[])
    )

    def evidence_ids(self) -> set[str]:
        return {item.evidence_id for item in self.evidences}

    def get_evidence(self, evidence_id: str) -> EvidenceItem | None:
        for item in self.evidences:
            if item.evidence_id == evidence_id:
                return item
        return None

    def find_by_type(self, source_type: str) -> list[EvidenceItem]:
        return [item for item in self.evidences if item.source_type == source_type]

    def validate_against_json_schema(self, schema_path: Path) -> None:
        """Validate serialized payload against contracts/evidence-store.schema.json."""
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        payload = self.model_dump(mode="json")
        jsonschema.validate(instance=payload, schema=schema)


class IncidentInput(BaseModel):
    date: str
    type: str = "collision"
    location: str | None = None
    description: str = ""
    estimated_amount_eur: float | None = None


class PolicyInput(BaseModel):
    policy_id: str
    product: str = "auto-standard"
    effective_from: str = "2026-01-01"
    effective_to: str = "2026-12-31"
    coverage: list[str] | str = Field(default_factory=lambda: ["collision_damage"])
    deductible_eur: float = 0.0

    @field_validator("coverage", mode="before")
    @classmethod
    def _normalize_coverage(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            norm = value.strip().lower().replace(" ", "_")
            if "collision" in norm:
                return ["collision_damage"]
            return [norm]
        return [str(v).strip().lower() for v in value]


class AttachmentInput(BaseModel):
    type: Literal["image", "pdf", "audio", "document"]
    path: str


class ClaimInput(BaseModel):
    """Normalized incoming claim bundle supporting both sample-claim and synthetic-dataset formats."""

    claim_id: str
    domain: str = "auto"
    declared_at: str | None = None
    incident: IncidentInput
    policy: PolicyInput | None = None
    policy_id: str | None = None
    estimated_amount_eur: float | None = None
    attachments: list[AttachmentInput | str] = Field(default_factory=list)
    reported_by: str = "policyholder"
    base_dir: str | None = None

    def resolved_declared_amount(self) -> float | None:
        if self.estimated_amount_eur is not None:
            return self.estimated_amount_eur
        return self.incident.estimated_amount_eur

    def normalized_attachments(self) -> list[AttachmentInput]:
        result: list[AttachmentInput] = []
        for att in self.attachments:
            if isinstance(att, AttachmentInput):
                result.append(att)
            else:
                suffix = Path(att).suffix.lower()
                if suffix in {".svg", ".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                    att_type: Literal["image", "pdf", "audio", "document"] = "image"
                elif suffix in {".pdf", ".txt", ".md"}:
                    att_type = "pdf"
                elif suffix in {".wav", ".mp3", ".ogg", ".m4a"}:
                    att_type = "audio"
                else:
                    att_type = "document"
                result.append(AttachmentInput(type=att_type, path=att))
        return result


class ClauseMatch(BaseModel):
    clause_id: str
    title: str
    text: str
    bm25_score: float = 0.0
    tfidf_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0


class FraudSignalDetail(BaseModel):
    signal_id: str
    description: str
    weight: float
    supporting_evidence_ids: list[str] = Field(default_factory=list)


class StageTelemetry(BaseModel):
    stage: str
    status: Literal["ok", "warning", "failed", "skipped"] = "ok"
    latency_ms: float = 0.0
    details: str = ""


class CitationValidationReport(BaseModel):
    valid: bool
    level1_ok: bool
    level2_ok: bool
    level3_ok: bool
    invalid_ids: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class DecisionResult(BaseModel):
    """Final traceable claim decision aligned with RESULTS_EXPECTATIONS.md."""

    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float = Field(..., ge=0.0, le=1.0)
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str] = Field(default_factory=list)
    fraud_signal_details: list[FraudSignalDetail] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str
    letter: str = ""
    error_states: list[ErrorState] = Field(default_factory=list)
    retrieved_clauses: list[ClauseMatch] = Field(default_factory=list)
    citation_validation: CitationValidationReport | None = None
    evidence_store: EvidenceStore
    stage_telemetry: list[StageTelemetry] = Field(default_factory=list)
    total_latency_ms: float = 0.0
    estimated_cost_usd: float = 0.0
    processed_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    human_resolution: dict[str, Any] | None = None

    def to_compact_summary(self) -> dict[str, Any]:
        """Return the compact summary format shown in RESULTS_EXPECTATIONS.md."""
        return {
            "claim_id": self.claim_id,
            "decision": self.decision,
            "route": self.route,
            "fraud_score": round(self.fraud_score, 4),
            "fraud_risk": self.fraud_risk,
            "fraud_signals": self.fraud_signals,
            "eligible_amount_eur": self.eligible_amount_eur,
            "citations": self.citations,
            "confidence": round(self.confidence, 4),
            "needs_human_review": self.needs_human_review,
            "explanation": self.explanation,
        }
