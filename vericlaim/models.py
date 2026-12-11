"""Shared, typed contracts for VeriClaim (see CONTRACTS.md).

EvidenceStore mirrors ``contracts/evidence-store.schema.json``; extra fields
(``pipeline_status``, ``error_states``) are allowed by that schema.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"
CLAUSE_ID_PATTERN = r"^C-\d{2}$"
_EVIDENCE_RE = re.compile(EVIDENCE_ID_PATTERN)
_CLAUSE_RE = re.compile(CLAUSE_ID_PATTERN)

SourceType = Literal["form", "image", "pdf", "audio", "contract"]
AttachmentType = Literal["image", "pdf", "audio", "unknown"]

_EXTENSION_TYPES: dict[str, AttachmentType] = {
    ".svg": "image",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".pdf": "pdf",
    ".txt": "pdf",  # the repo's "PDF" estimate is a .txt stand-in
    ".wav": "audio",
    ".mp3": "audio",
}


class ErrorState(StrEnum):
    """Minimal error states from ARCHITECTURE.md."""

    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


# --- Claim input ---------------------------------------------------------------------


class Attachment(BaseModel):
    type: AttachmentType
    path: str

    @classmethod
    def from_path(cls, path: str) -> Attachment:
        return cls(type=_EXTENSION_TYPES.get(Path(path).suffix.lower(), "unknown"), path=path)

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> Attachment:
        """Format A entry; an unexpected declared type falls back to the file extension."""
        declared = str(raw.get("type", "")).lower()
        if declared in ("image", "pdf", "audio"):
            return cls(type=declared, path=raw["path"])
        return cls.from_path(raw["path"])

    def resolved(self, base_dir: Path) -> Path:
        return base_dir / self.path


class Incident(BaseModel):
    date: dt.date
    type: str | None = None
    description: str = ""
    location: str | None = None


class Policy(BaseModel):
    policy_id: str
    coverage: list[str]
    deductible_eur: float = Field(ge=0)
    product: str | None = None
    effective_from: dt.date | None = None
    effective_to: dt.date | None = None

    @field_validator("coverage", mode="before")
    @classmethod
    def _coverage_as_list(cls, v: Any) -> Any:
        return [v] if isinstance(v, str) else v


class ClaimInput(BaseModel):
    """One normalized claim, whatever the source format (A: sample-claim, B: synthetic-dataset)."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    declared_at: dt.datetime | None = None
    incident: Incident
    declared_amount_eur: float | None = Field(default=None, ge=0)
    policy_id: str | None = None
    policy: Policy | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    reported_by: str | None = None
    source_format: Literal["A", "B"]
    base_dir: Path

    @classmethod
    def from_format_a(cls, raw: dict[str, Any], base_dir: Path) -> ClaimInput:
        """Nested format of data/sample-claim/claim.json (policy embedded, typed attachments)."""
        incident = dict(raw["incident"])
        amount = incident.pop("estimated_amount_eur", None)
        policy_raw = raw.get("policy")
        return cls(
            claim_id=raw["claim_id"],
            domain=raw.get("domain", "auto"),
            declared_at=raw.get("declared_at"),
            incident=Incident(**incident),
            declared_amount_eur=amount,
            policy_id=policy_raw.get("policy_id") if policy_raw else None,
            policy=Policy.model_validate(policy_raw) if policy_raw else None,
            attachments=[Attachment.from_raw(a) for a in raw.get("attachments", [])],
            source_format="A",
            base_dir=base_dir,
        )

    @classmethod
    def from_format_b(cls, raw: dict[str, Any], policies: list[Policy], base_dir: Path) -> ClaimInput:
        """Flat format of data/synthetic-dataset/claims.json (policy looked up by id, path strings)."""
        by_id = {p.policy_id: p for p in policies}
        return cls(
            claim_id=raw["claim_id"],
            incident=Incident(**raw["incident"]),
            declared_amount_eur=raw.get("estimated_amount_eur"),
            policy_id=raw.get("policy_id"),
            policy=by_id.get(raw.get("policy_id", "")),
            attachments=[Attachment.from_path(p) for p in raw.get("attachments", [])],
            reported_by=raw.get("reported_by"),
            source_format="B",
            base_dir=base_dir,
        )


# --- Evidence ------------------------------------------------------------------------


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    claim: str
    confidence: float = Field(ge=0, le=1)
    source_ref: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class Fraud(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: Fraud
    consistency: Consistency
    pipeline_status: dict[str, str] = Field(default_factory=dict)
    error_states: list[ErrorState] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> EvidenceStore:
        counts = Counter(e.evidence_id for e in self.evidences)
        dups = {i for i, n in counts.items() if n > 1}
        if dups:
            raise ValueError(f"duplicate evidence_id(s): {sorted(dups)}")
        return self

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def to_json_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_none=True)


# --- Agents, decision, trace ---------------------------------------------------------


class AgentResult(BaseModel):
    agent: str
    status: Literal["ok", "low_quality", "extraction_failed"] = "ok"
    evidences: list[Evidence] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0


class Decision(BaseModel):
    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float | None = Field(default=None, ge=0, le=1)
    fraud_risk: Literal["low", "high", "unknown"]
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = Field(default=None, ge=0)
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str = ""
    error_states: list[ErrorState] = Field(default_factory=list)

    @field_validator("citations")
    @classmethod
    def _citation_format(cls, v: list[str]) -> list[str]:
        bad = [c for c in v if not (_EVIDENCE_RE.fullmatch(c) or _CLAUSE_RE.fullmatch(c))]
        if bad:
            raise ValueError(f"citations must be ev-* or C-NN ids, got {bad}")
        return v

    @model_validator(mode="after")
    def _routing_rules(self) -> Decision:
        if self.route != "automatic" and not self.needs_human_review:
            raise ValueError(f"route {self.route!r} requires needs_human_review=True")
        if self.route == "automatic":
            if self.needs_human_review:
                raise ValueError("an automatic route cannot set needs_human_review=True")
            if self.decision == "undetermined":
                raise ValueError("an undetermined decision must go to human or fraud review")
            if not self.evidence_citations():
                raise ValueError("an automatic decision must cite at least one ev-* evidence")
        return self

    def evidence_citations(self) -> list[str]:
        return [c for c in self.citations if c.startswith("ev-")]

    def clause_citations(self) -> list[str]:
        return [c for c in self.citations if _CLAUSE_RE.fullmatch(c)]


class StepTiming(BaseModel):
    step: str
    status: str
    latency_ms: float


class RunTrace(BaseModel):
    claim_id: str
    steps: list[StepTiming] = Field(default_factory=list)
    regenerations: int = 0
    schema_errors: int = 0

    @property
    def total_ms(self) -> float:
        return sum(s.latency_ms for s in self.steps)
