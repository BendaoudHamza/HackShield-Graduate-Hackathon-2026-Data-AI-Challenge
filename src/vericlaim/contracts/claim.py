"""Typed models for the incoming claim folder.

The models tolerate the two shapes used by the shipped data: the demonstration form
(``data/sample-claim/claim.json``), where the estimated amount sits inside the incident
block, and the synthetic dataset form (``data/synthetic-dataset/claims.json``), where it
sits at the top level and attachments are bare path strings. Both are normalised into a
single :class:`ClaimForm`.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AttachmentKind(str, Enum):
    """How an attachment is handled downstream."""

    IMAGE = "image"
    PDF = "pdf"
    DOCUMENT = "document"
    AUDIO = "audio"
    UNKNOWN = "unknown"


class AttachmentRef(BaseModel):
    """An attachment as declared in the claim form."""

    type: str | None = None
    path: str

    @field_validator("path")
    @classmethod
    def _path_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("attachment path must not be empty")
        return value


class Incident(BaseModel):
    """The declared incident."""

    model_config = ConfigDict(extra="allow")

    date: dt.date
    type: str | None = None
    location: str | None = None
    description: str = ""
    estimated_amount_eur: Decimal | None = Field(default=None, gt=0)


class PolicyRef(BaseModel):
    """Inline policy information carried by the claim form itself."""

    model_config = ConfigDict(extra="allow")

    policy_id: str | None = None
    coverage: str | None = None
    deductible_eur: Decimal | None = Field(default=None, ge=0)


class Policy(BaseModel):
    """A policy as stored in the policy book (``policies.json``)."""

    model_config = ConfigDict(extra="allow")

    policy_id: str
    product: str | None = None
    effective_from: dt.date
    effective_to: dt.date
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: Decimal = Field(default=Decimal("0"), ge=0)


class ClaimForm(BaseModel):
    """The parsed ``claim.json`` of a claim folder."""

    model_config = ConfigDict(extra="allow")

    claim_id: str
    domain: str = "auto"
    declared_at: dt.datetime | None = None
    incident: Incident
    policy: PolicyRef | None = None
    policy_id: str | None = None
    estimated_amount_eur: Decimal | None = Field(default=None, gt=0)
    attachments: list[AttachmentRef] = Field(default_factory=list)
    reported_by: str | None = None

    @field_validator("attachments", mode="before")
    @classmethod
    def _normalise_attachments(cls, value: object) -> object:
        """Accept bare path strings alongside explicit attachment objects."""
        if not isinstance(value, list):
            return value
        normalised: list[object] = []
        for item in value:
            if isinstance(item, str):
                normalised.append({"path": item})
            else:
                normalised.append(item)
        return normalised

    @property
    def amount_eur(self) -> Decimal | None:
        """The estimated amount, wherever the form shape keeps it."""
        return self.estimated_amount_eur or self.incident.estimated_amount_eur

    @property
    def effective_policy_id(self) -> str | None:
        """The policy identifier declared at the top level or inside the policy block."""
        if self.policy_id:
            return self.policy_id
        if self.policy is not None:
            return self.policy.policy_id
        return None


class Attachment(BaseModel):
    """An attachment resolved on disk."""

    path: Path
    relative_path: str
    kind: AttachmentKind = AttachmentKind.UNKNOWN
    declared_type: str | None = None
    exists: bool = False
    size_bytes: int | None = None


class ClaimFolder(BaseModel):
    """A claim folder parsed from disk."""

    root: Path
    form: ClaimForm
    attachments: list[Attachment] = Field(default_factory=list)
    policy: Policy | None = None
