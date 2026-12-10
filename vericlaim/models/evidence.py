"""EvidenceStore models, mirroring ``contracts/evidence-store.schema.json``.

The official JSON Schema is the source of truth. These models add no field to
it; they are slightly stricter in two places, both documented in
``docs/contracts.md``:

* unknown fields are rejected (``extra="forbid"``) so typos fail loudly;
* evidence ids must be unique inside a store, because decisions cite them.

Per-evidence status (``ok``, ``missing``, ``extraction_failed``...) lives in the
schema's free ``attributes`` object under the key ``status``.
"""

from __future__ import annotations

from collections import Counter
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"
# Placeholder marker in the fraud / consistency blocks before those analyses run (pipeline Task 04).
NOT_ASSESSED_PREFIX = "not_assessed:"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceType(StrEnum):
    FORM = "form"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"
    CONTRACT = "contract"


class EvidenceStatus(StrEnum):
    """Values for ``Evidence.attributes["status"]``. Absent status means ``ok``."""

    OK = "ok"
    MISSING = "missing"
    EXTRACTION_FAILED = "extraction_failed"
    LOW_QUALITY = "low_quality"
    SKIPPED = "skipped"


class Evidence(_Strict):
    """One atomic, sourced fact about a claim."""

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    source_ref: str | None = None
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] | None = None

    @field_validator("attributes")
    @classmethod
    def _check_status(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value and "status" in value:
            EvidenceStatus(value["status"])  # raises ValueError on an unknown status
        return value

    @property
    def status(self) -> EvidenceStatus:
        return EvidenceStatus((self.attributes or {}).get("status", EvidenceStatus.OK))


class FraudAssessment(_Strict):
    """The store's ``fraud`` block: score in [0, 1] and human-readable signals."""

    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)


class ConsistencyStatus(StrEnum):
    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class ConsistencyAssessment(_Strict):
    """The store's ``consistency`` block."""

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(_Strict):
    """The single typed record of facts about one claim.

    Contradictory facts are kept side by side as separate evidences; the
    consistency block names them. Nothing is merged or deleted.
    """

    claim_id: str = Field(min_length=1)
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudAssessment
    consistency: ConsistencyAssessment

    @model_validator(mode="after")
    def _unique_ids(self) -> EvidenceStore:
        counts = Counter(e.evidence_id for e in self.evidences)
        duplicates = sorted(i for i, n in counts.items() if n > 1)
        if duplicates:
            raise ValueError(f"duplicate evidence_id(s): {', '.join(duplicates)}")
        return self

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def by_source(self, source_type: SourceType | str) -> list[Evidence]:
        return [e for e in self.evidences if e.source_type == source_type]

    def add(self, evidence: Evidence) -> None:
        """Append one evidence (the store is append-only); reject a duplicate id."""
        if evidence.evidence_id in self.ids():
            raise ValueError(f"duplicate evidence_id: {evidence.evidence_id}")
        self.evidences.append(evidence)

    def to_json_dict(self) -> dict[str, Any]:
        """Serialise for the official schema (omits ``None``: the schema has no nullable field)."""
        return self.model_dump(mode="json", exclude_none=True)


def is_provisional(store: EvidenceStore) -> bool:
    """True while the fraud or consistency block is still a ``not_assessed`` placeholder."""
    markers = [*store.fraud.signals, *store.consistency.issues]
    return any(str(m).startswith(NOT_ASSESSED_PREFIX) for m in markers)
