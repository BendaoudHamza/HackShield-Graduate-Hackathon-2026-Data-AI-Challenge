"""Core Pydantic v2 data contracts and JSON Schema validation for VeriClaim."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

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

_CONTRACT_PATH = (
    Path(__file__).resolve().parent.parent / "contracts" / "evidence-store.schema.json"
)


class EvidenceItem(BaseModel):
    """Single structured finding emitted by a modality specialist or contract lookup."""

    evidence_id: str = Field(..., pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    claim: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0, allow_inf_nan=False)
    source_ref: Optional[str] = None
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


class DecisionResult(BaseModel):
    """Final adjudication output produced from the EvidenceStore and policy clauses."""

    claim_id: str = Field(..., min_length=1)
    decision: DecisionType
    cited_evidence_ids: list[str]
    rationale: str
    draft_letter: str
    error_state: Optional[ErrorState] = None
    latency_ms: Optional[float] = Field(default=None, ge=0.0, allow_inf_nan=False)


@lru_cache(maxsize=1)
def _get_evidence_store_validator() -> Draft202012Validator:
    schema = json.loads(_CONTRACT_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_against_contract(store: EvidenceStore) -> None:
    """Validate an EvidenceStore against contracts/evidence-store.schema.json."""
    validator = _get_evidence_store_validator()
    validator.validate(store.model_dump(exclude_none=True))
