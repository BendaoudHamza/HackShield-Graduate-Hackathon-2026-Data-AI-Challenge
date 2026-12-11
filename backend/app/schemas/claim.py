from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


class Attachment(BaseModel):
    """Reference to one file submitted with a claim."""

    model_config = ConfigDict(str_strip_whitespace=True)

    type: str = Field(description="Use 'unknown' when the source omits its type.")
    path: str = Field(min_length=1)


class Incident(BaseModel):
    """Normalized incident facts supplied by the claimant."""

    model_config = ConfigDict(str_strip_whitespace=True)

    date: date
    description: str
    type: str | None = None
    location: str | None = None


class Claim(BaseModel):
    """Initial internal claim DTO shared by the AXA claim input formats."""

    model_config = ConfigDict(str_strip_whitespace=True)

    claim_id: str = Field(min_length=1)
    policy_id: str = Field(min_length=1)
    domain: Literal["auto"] = "auto"
    declared_at: datetime | None = None
    reported_by: str | None = None
    incident: Incident
    estimated_amount_eur: FiniteFloat = Field(ge=0)
    attachments: list[Attachment]
    # Keep the sample claim's source policy details intact without modeling policy rules.
    policy: dict[str, Any] | None = None
