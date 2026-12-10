"""Intake result: the contract between claim intake and the extraction agents.

Statuses follow the roadmap PDF (section 8-A) and ARCHITECTURE.md:

* ``valid``: structurally valid, every required item is present and usable;
* ``valid_with_gaps``: structurally valid, but a required item or a referenced
  file is missing. Processing continues; the gaps later force human review
  (clause C-03: missing evidence is not fraud);
* ``low_quality``: an attachment exists but is unusable (empty, unreadable,
  content not matching its extension). Usable parts can still be processed;
* ``invalid_input``: the claim cannot be processed (malformed JSON or fields,
  unknown policy, unsupported file type, unsafe attachment path).

Precedence when several apply: invalid_input > low_quality > valid_with_gaps > valid.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.models.claim import Claim, Policy
from vericlaim.models.decision import ErrorState


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IntakeStatus(StrEnum):
    VALID = "valid"
    VALID_WITH_GAPS = "valid_with_gaps"
    LOW_QUALITY = "low_quality"
    INVALID_INPUT = "invalid_input"


class AttachmentKind(StrEnum):
    IMAGE = "image"  # .svg .png .jpg .jpeg
    DOCUMENT = "document"  # .pdf .txt


class AttachmentStatus(StrEnum):
    OK = "ok"
    UNSAFE_PATH = "unsafe_path"  # escapes the allowed input root, or is not a local path
    UNSUPPORTED_TYPE = "unsupported_type"
    MISSING = "missing"  # referenced but not found on disk
    EMPTY = "empty"
    UNREADABLE = "unreadable"  # not a regular file, or cannot be opened
    CONTENT_MISMATCH = "content_mismatch"  # bytes do not match the extension


class RequiredItem(StrEnum):
    """Items a claim must provide (clause C-03, PDF section 8-A step 5)."""

    DESCRIPTION = "description"
    DAMAGE_PHOTO = "damage_photo"
    REPAIR_ESTIMATE = "repair_estimate"


class IssueCode(StrEnum):
    MALFORMED_FILE = "malformed_file"
    INVALID_STRUCTURE = "invalid_structure"
    INVALID_FIELD = "invalid_field"
    UNKNOWN_POLICY = "unknown_policy"
    POLICY_NOT_IN_REGISTRY = "policy_not_in_registry"
    POLICY_MISMATCH = "policy_mismatch"
    INCIDENT_TYPE_MISSING = "incident_type_missing"
    NO_EVIDENCE_RULES = "no_evidence_rules"
    MISSING_EVIDENCE = "missing_evidence"
    UNSAFE_PATH = "unsafe_path"
    UNSUPPORTED_TYPE = "unsupported_type"
    ATTACHMENT_MISSING = "attachment_missing"
    ATTACHMENT_EMPTY = "attachment_empty"
    ATTACHMENT_UNREADABLE = "attachment_unreadable"
    CONTENT_MISMATCH = "content_mismatch"


class IntakeIssue(_Strict):
    code: IssueCode
    message: str = Field(min_length=1)
    location: str | None = None  # field path (e.g. "incident.date") or attachment path


class AttachmentCheck(_Strict):
    """Result of checking one attachment reference. File contents are not processed."""

    path: str  # as written in the claim
    declared_type: str | None = None  # as stated by the claimant; not trusted
    resolved_path: Path | None = None  # absolute path, set once the reference is known to be safe
    extension: str
    kind: AttachmentKind | None = None  # from the extension; None if unsupported
    status: AttachmentStatus
    size_bytes: int | None = None
    message: str | None = None

    @property
    def usable(self) -> bool:
        return self.status == AttachmentStatus.OK


class IntakeResult(_Strict):
    """Outcome of intake for one claim. Extraction agents receive this, never the raw JSON."""

    claim_id: str | None  # from the raw input when available, even if the claim is invalid
    source_ref: str  # where the claim came from, e.g. "data/synthetic-dataset/claims.json#/1"
    status: IntakeStatus
    claim: Claim | None = None
    policy: Policy | None = None  # registry record; None when only the claim's embedded block exists
    attachments: list[AttachmentCheck] = Field(default_factory=list)
    missing: list[RequiredItem] = Field(default_factory=list)
    errors: list[IntakeIssue] = Field(default_factory=list)
    warnings: list[IntakeIssue] = Field(default_factory=list)
    raw: Any = Field(default=None, repr=False)  # original input, kept untouched for traceability

    @model_validator(mode="after")
    def _coherent(self) -> IntakeResult:
        if self.status == IntakeStatus.INVALID_INPUT and not self.errors:
            raise ValueError("invalid_input requires at least one error")
        if self.status != IntakeStatus.INVALID_INPUT and (self.errors or self.claim is None):
            raise ValueError("only invalid_input may carry errors or lack a normalised claim")
        if self.status == IntakeStatus.VALID and (self.missing or any(not a.usable for a in self.attachments)):
            raise ValueError("valid requires no missing item and only usable attachments")
        return self

    @property
    def can_proceed(self) -> bool:
        """True when extraction can run (possibly on a subset of attachments)."""
        return self.status != IntakeStatus.INVALID_INPUT

    @property
    def error_states(self) -> list[ErrorState]:
        """The ARCHITECTURE.md error state this intake outcome maps to, if any."""
        mapping = {IntakeStatus.INVALID_INPUT: ErrorState.INVALID_INPUT, IntakeStatus.LOW_QUALITY: ErrorState.LOW_QUALITY}
        return [mapping[self.status]] if self.status in mapping else []

    def usable_attachments(self, kind: AttachmentKind | None = None) -> list[AttachmentCheck]:
        return [a for a in self.attachments if a.usable and (kind is None or a.kind == kind)]
