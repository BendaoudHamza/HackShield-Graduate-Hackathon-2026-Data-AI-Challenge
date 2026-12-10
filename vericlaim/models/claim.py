"""Canonical claim and policy models.

The kit ships two claim layouts (data/sample-claim vs data/synthetic-dataset).
Both are converted to ``ClaimFile`` by ``vericlaim.ingest.adapters``; nothing
downstream reads the original layouts (docs/DECISIONS.md D-01).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import DetectedType


class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    type: str = Field(description="Normalised incident type, e.g. 'collision', 'mechanical_failure'.")
    description: str
    location: str | None = None


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attachment_id: str = Field(description="Stable id within the claim, e.g. 'att-1'.")
    path: str = Field(description="Path as given in the claim file (relative to the claim file).")
    resolved_path: str | None = Field(default=None, description="Absolute path after resolution; None if missing.")
    declared_type: str | None = Field(default=None, description="Type claimed by the file ('image', 'pdf', ...).")
    detected_type: DetectedType = "unknown"
    sha256: str | None = None
    exists: bool = False
    readable: bool = False


class ClaimFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    domain: Literal["auto"] = "auto"
    policy_id: str
    incident: Incident
    declared_at: datetime | None = None
    # A claimed amount is a finite, non-negative number: NaN, infinities and negative amounts are invalid input.
    estimated_amount_eur: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    reported_by: str | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    source_schema: Literal["synthetic_v1", "sample_v1"]
    source_path: str | None = None


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: str
    product: str | None = None
    effective_from: date
    effective_to: date
    coverage: list[str]
    deductible_eur: float = 0
