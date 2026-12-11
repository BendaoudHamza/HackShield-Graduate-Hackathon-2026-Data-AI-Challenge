from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ReviewDecision = Literal["covered", "not_covered"]


class PortalSubmission(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    policy_id: str = Field(min_length=1, max_length=80)
    incident_type: Literal["collision", "mechanical_failure"]
    incident_date: date
    description: str = Field(min_length=10, max_length=3000)
    estimated_amount_eur: float = Field(ge=0, allow_inf_nan=False)


class PortalAttachment(BaseModel):
    id: int
    name: str
    category: Literal["image", "document"]
    size: int


class PortalDecision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    decision: ReviewDecision
    reason: str = Field(min_length=5, max_length=1500)


class ClaimTracking(BaseModel):
    claim_id: str
    status: Literal["in_review", "decided"]
    created_at: datetime
    decided_at: datetime | None = None
    decision: ReviewDecision | None = None
    reason: str | None = None


class ReviewClaim(ClaimTracking):
    submission: PortalSubmission
    attachments: list[PortalAttachment]
