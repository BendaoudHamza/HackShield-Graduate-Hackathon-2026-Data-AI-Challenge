"""Evidence store models, bound to the repository contract.

The serialized shape validates against ``contracts/evidence-store.schema.json`` at the
repository root. The contract is deliberately narrow: evidence entries carry a short
claim, a confidence and optional typed attributes; the fraud section carries a score and
human-readable signal strings; the consistency section carries a status and issue
strings. Richer working structures — per-signal weights, audit details, decision
metadata — live in their own modules and are never serialized into the store.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"
_EVIDENCE_ID_RE = re.compile(EVIDENCE_ID_PATTERN)


class SourceType(str, Enum):
    """The modality an evidence entry originates from."""

    FORM = "form"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"
    CONTRACT = "contract"


class ConsistencyStatus(str, Enum):
    """The overall coherence of a claim folder."""

    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class Evidence(BaseModel):
    """One structured conclusion produced by a specialist."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    source_ref: str = ""
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, object] = Field(default_factory=dict)

    @property
    def is_contract(self) -> bool:
        return self.source_type is SourceType.CONTRACT


class FraudSummary(BaseModel):
    """The fraud section of the store: a score and its human-readable signals."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(default=0.0, ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class ConsistencyReport(BaseModel):
    """The consistency section of the store."""

    model_config = ConfigDict(extra="forbid")

    status: ConsistencyStatus = ConsistencyStatus.CONSISTENT
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    """The shared, typed space specialists write to and downstream stages read.

    Duplicate identifiers are rejected at construction so that a citation can never be
    ambiguous. Use :meth:`with_evidence` to add entries with re-validation.
    """

    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudSummary = Field(default_factory=FraudSummary)
    consistency: ConsistencyReport = Field(default_factory=ConsistencyReport)

    @model_validator(mode="after")
    def _unique_evidence_ids(self) -> "EvidenceStore":
        seen: set[str] = set()
        duplicates: set[str] = set()
        for evidence in self.evidences:
            if evidence.evidence_id in seen:
                duplicates.add(evidence.evidence_id)
            seen.add(evidence.evidence_id)
        if duplicates:
            raise ValueError(f"duplicate evidence ids: {sorted(duplicates)}")
        return self

    def evidence_ids(self) -> set[str]:
        """Every evidence identifier present in the store."""
        return {evidence.evidence_id for evidence in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        """Resolve an evidence entry by identifier."""
        for evidence in self.evidences:
            if evidence.evidence_id == evidence_id:
                return evidence
        return None

    def attribute(self, evidence_id: str, name: str) -> object | None:
        """Read one attribute of one evidence entry, or ``None`` when absent."""
        entry = self.get(evidence_id)
        if entry is None:
            return None
        return entry.attributes.get(name)

    def with_evidence(self, *items: Evidence) -> "EvidenceStore":
        """Return a new store with ``items`` appended, re-validating identifiers."""
        return EvidenceStore(
            claim_id=self.claim_id,
            domain=self.domain,
            evidences=[*self.evidences, *items],
            fraud=self.fraud,
            consistency=self.consistency,
        )


def is_valid_evidence_id(value: str) -> bool:
    """Whether ``value`` matches the contract's identifier pattern."""
    return _EVIDENCE_ID_RE.fullmatch(value) is not None
