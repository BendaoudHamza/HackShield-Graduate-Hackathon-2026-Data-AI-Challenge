"""Normalized, JSON-safe business attributes shared by specialist agents."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from backend.evidence.models import Severity, StrictModel


class FormAttributes(StrictModel):
    incident_date: date | None = None
    incident_type: Literal["collision", "mechanical_failure", "theft", "glass", "other", "unknown"] | None = None
    amount_eur: float | None = Field(default=None, ge=0)
    incident_description: str | None = None
    policy_id: str | None = None
    reported_by: Literal["policyholder", "third_party", "agent", "unknown"] | None = None


class DocumentAttributes(StrictModel):
    document_type: Literal["repair_estimate", "police_report", "invoice", "other", "unknown"]
    amount_eur: float | None = Field(default=None, ge=0)
    estimate_date: date | None = None
    document_reference: str | None = None
    currency: Literal["EUR"] | None = None
    extraction_quality: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def currency_accompanies_amount(self) -> "DocumentAttributes":
        if self.amount_eur is not None and self.currency != "EUR":
            raise ValueError("currency=EUR is required when amount_eur is present")
        return self


class VisionAttributes(StrictModel):
    zone: Literal["front_bumper", "rear_bumper", "left_front_door", "left_rear_door", "right_front_door", "right_rear_door", "hood", "roof", "trunk", "windshield", "other", "unknown"]
    severity: Severity
    damage_type: Literal["scratch", "dent", "crack", "broken", "deformation", "other", "unknown"] | None = None
    bbox_normalized: tuple[float, float, float, float] | None = None
    image_width_px: int | None = Field(default=None, gt=0)
    image_height_px: int | None = Field(default=None, gt=0)
    zone_raw: str | None = None

    @model_validator(mode="after")
    def bounding_box_is_normalized(self) -> "VisionAttributes":
        if self.bbox_normalized is not None and any(not 0 <= value <= 1 for value in self.bbox_normalized):
            raise ValueError("bbox_normalized values must be between 0 and 1")
        return self


class AudioAttributes(StrictModel):
    transcript: str
    language_code: str | None = None
    incident_date: date | None = None
    amount_eur: float | None = Field(default=None, ge=0)
    speaker_count: int | None = Field(default=None, ge=1)
    transcription_confidence: float | None = Field(default=None, ge=0, le=1)
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)


class ContractAttributes(StrictModel):
    clause_id: str = Field(pattern=r"^C-\d{2}$")
    clause_title: str
    clause_text: str
    retrieval_method: Literal["bm25", "semantic", "hybrid"]
    retrieval_score: float | None = None
    coverage_key: str | None = None
    is_exclusion: bool | None = None
    policy_id: str | None = None
