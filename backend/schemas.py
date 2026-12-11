"""Core Pydantic v2 data contracts and JSON Schema validation for VeriClaim."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from jsonschema import Draft202012Validator
from pydantic import BaseModel, Field, field_validator

SourceType = Literal["form", "image", "pdf", "audio", "contract"]
ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]
ErrorState = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]
DecisionType = Literal["covered", "not_covered", "human_review", "fraud_review"]
RouteType = Literal["automatic", "human_review", "fraud_review"]
LetterSource = str

_CONTRACT_PATH = (
    Path(__file__).resolve().parent.parent / "contracts" / "evidence-store.schema.json"
)


class EvidenceItem(BaseModel):
    """Single structured finding emitted by a modality specialist or contract lookup."""

    evidence_id: str = Field(..., pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    claim: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    source_ref: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("claim")
    @classmethod
    def _claim_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("claim must be a non-empty string")
        return value


class FraudAssessment(BaseModel):
    """Explainable fraud risk score and supporting signal descriptions."""

    score: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    signals: list[str] = Field(default_factory=list)


class ConsistencyCheck(BaseModel):
    """Cross-modal consistency verdict and identified contradictions."""

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """Validated evidence boundary consumed by the blind arbiter."""

    claim_id: str = Field(..., min_length=1)
    domain: Literal["auto"] = "auto"
    evidences: list[EvidenceItem]
    fraud: FraudAssessment
    consistency: ConsistencyCheck

    @field_validator("claim_id")
    @classmethod
    def _claim_id_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("claim_id must be non-empty")
        return value


class DecisionResult(BaseModel):
    """Final adjudication output produced from the EvidenceStore and policy clauses."""

    claim_id: str = Field(..., min_length=1)
    decision: DecisionType
    route: RouteType
    confidence: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    fraud_score: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = Field(
        default=None, ge=0.0, allow_inf_nan=False
    )
    needs_human_review: bool
    cited_evidence_ids: list[str]
    rationale: str
    draft_letter: str
    counterfactual: str | None = None
    letter_source: LetterSource = "template_fallback"
    error_state: ErrorState | None = None
    latency_ms: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)

    @field_validator("claim_id")
    @classmethod
    def _claim_id_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("claim_id must be non-empty")
        return value

    def to_submission_dict(self) -> dict[str, Any]:
        """Serialize into the RESULTS_EXPECTATIONS submission format."""
        return {
            "claim_id": self.claim_id,
            "decision": self.decision,
            "route": self.route,
            "fraud_score": round(self.fraud_score, 4),
            "fraud_signals": list(self.fraud_signals),
            "eligible_amount_eur": (
                round(self.eligible_amount_eur, 2)
                if self.eligible_amount_eur is not None
                else None
            ),
            "citations": list(self.cited_evidence_ids),
            "confidence": round(self.confidence, 4),
            "needs_human_review": self.needs_human_review,
            "explanation": self.rationale,
            "counterfactual": self.counterfactual,
            "draft_letter": self.draft_letter,
            "letter_source": self.letter_source,
            "error_state": self.error_state,
            "latency_ms": self.latency_ms,
        }


def build_invalid_input_result(
    claim_id: str,
    rationale: str,
    *,
    latency_ms: float = 0.0,
    counterfactual: str | None = None,
    subject_suffix: str = "Incomplete or Invalid Submission",
) -> DecisionResult:
    """Build a standardized invalid_input DecisionResult shared by CLI and orchestrator."""
    return DecisionResult(
        claim_id=claim_id,
        decision="human_review",
        route="human_review",
        confidence=0.0,
        fraud_score=0.0,
        fraud_signals=[],
        eligible_amount_eur=None,
        needs_human_review=True,
        cited_evidence_ids=[],
        rationale=rationale,
        draft_letter=(
            f"Subject: Claim {claim_id} - {subject_suffix}\n\n"
            f"{rationale} Your file has been routed for manual intake review."
        ),
        counterfactual=counterfactual
        or (
            "Could be adjudicated once mandatory claim fields (claim_id, incident_date, "
            "damage_type, declared_amount) and valid attachment formats are provided."
        ),
        letter_source="template_fallback",
        error_state="invalid_input",
        latency_ms=latency_ms,
    )


@lru_cache(maxsize=1)
def _get_evidence_store_validator() -> Draft202012Validator:
    schema = json.loads(_CONTRACT_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_against_contract(store: EvidenceStore) -> None:
    """Validate an EvidenceStore against contracts/evidence-store.schema.json."""
    validator = _get_evidence_store_validator()
    validator.validate(store.model_dump(exclude_none=True))
