"""Pydantic v2 mirror of contracts/evidence-store.schema.json with strict validation."""

import json
import re
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import jsonschema
from pydantic import BaseModel, Field, field_validator

EVIDENCE_ID_REGEX = re.compile(r"^ev-[a-z0-9-]+$")


class SourceType(StrEnum):
    """Allowed evidence source modalities per JSON Schema."""

    FORM = "form"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"
    CONTRACT = "contract"


class ConsistencyStatus(StrEnum):
    """Cross-modal consistency assessment statuses."""

    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class EvidenceItem(BaseModel):
    """Single traceable observation written by a specialist agent."""

    evidence_id: str = Field(description="Unique identifier matching ^ev-[a-z0-9-]+$.")
    source_type: SourceType
    source_ref: str | None = None
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("evidence_id")
    @classmethod
    def validate_evidence_id_format(cls, value: str) -> str:
        """Enforce the strict ^ev-[a-z0-9-]+$ naming rule from the schema."""
        if not EVIDENCE_ID_REGEX.match(value):
            raise ValueError(
                f"evidence_id '{value}' does not match required pattern '^ev-[a-z0-9-]+$'."
            )
        return value


class FraudAssessment(BaseModel):
    """Explainable fraud risk summary inside EvidenceStore."""

    score: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class ConsistencyAssessment(BaseModel):
    """Cross-modal consistency audit output."""

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """Typed boundary isolating raw claim files from the Blind Arbitrator."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[EvidenceItem] = Field(default_factory=list)
    fraud: FraudAssessment
    consistency: ConsistencyAssessment

    def evidence_ids(self) -> set[str]:
        """Return the set of all registered evidence_id keys."""
        return {item.evidence_id for item in self.evidences}

    def get_evidence(self, evidence_id: str) -> EvidenceItem | None:
        """Lookup an evidence item by ID."""
        for item in self.evidences:
            if item.evidence_id == evidence_id:
                return item
        return None


@lru_cache(maxsize=4)
def _load_contract_schema(schema_path: Path) -> dict[str, Any]:
    with schema_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)  # type: ignore[no-any-return]


def validate_against_contract_schema(store: EvidenceStore, schema_path: Path) -> None:
    """Validate an EvidenceStore instance directly against contracts/evidence-store.schema.json."""
    schema = _load_contract_schema(schema_path)
    payload = store.model_dump(mode="json", exclude_none=True)
    jsonschema.validate(instance=payload, schema=schema)
