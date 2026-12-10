"""Claim and policy models.

The starter repo has two claim layouts, and ``Claim`` accepts both:

* ``data/sample-claim/claim.json``: amount inside ``incident``, nested ``policy``
  object, attachments as ``{"type", "path"}`` objects, ``declared_at``;
* ``data/synthetic-dataset/claims.json``: flat ``policy_id`` and
  ``estimated_amount_eur``, ``incident.type``, attachments as path strings,
  ``reported_by``.

Only the shape is normalised here. Checking that attachments exist, that the
policy is known, or which evidence is missing belongs to ``vericlaim.intake``.
Attachment paths stay as written, relative to the claim file's directory.

Euro amounts are strict numbers: "1850" or true is rejected, not coerced.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Incident(_Strict):
    date: dt.date
    type: str | None = None  # e.g. "collision", "mechanical_failure"; absent in the sample claim
    description: str = Field(min_length=1)
    location: str | None = None


class Attachment(_Strict):
    path: str = Field(min_length=1)
    declared_type: str | None = None  # type stated by the claimant, if any; not trusted


class ClaimPolicyRef(_Strict):
    """Policy details embedded in a claim form (sample layout only)."""

    policy_id: str = Field(min_length=1)
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float | None = Field(default=None, ge=0, strict=True)

    @field_validator("coverage", mode="before")
    @classmethod
    def _coverage_as_list(cls, value: Any) -> Any:
        return [value] if isinstance(value, str) else value


class Claim(_Strict):
    """A claim form normalised to one shape."""

    claim_id: str = Field(min_length=1)
    domain: str = "auto"
    policy_id: str = Field(min_length=1)
    incident: Incident
    estimated_amount_eur: float = Field(gt=0, strict=True)
    attachments: list[Attachment] = Field(default_factory=list)
    declared_at: dt.datetime | None = None
    reported_by: str | None = None
    policy: ClaimPolicyRef | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalise_layout(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        incident = data.get("incident")
        if isinstance(incident, dict) and "estimated_amount_eur" in incident:
            incident = dict(incident)
            amount = incident.pop("estimated_amount_eur")
            if "estimated_amount_eur" in data and data["estimated_amount_eur"] != amount:
                raise ValueError("estimated_amount_eur given twice with different values")
            data["estimated_amount_eur"] = amount
            data["incident"] = incident
        policy = data.get("policy")
        if isinstance(policy, dict) and "policy_id" in policy:
            if "policy_id" in data and data["policy_id"] != policy["policy_id"]:
                raise ValueError("policy_id differs between the claim and its policy block")
            data.setdefault("policy_id", policy["policy_id"])
        if isinstance(data.get("attachments"), list):
            data["attachments"] = [_attachment(a) for a in data["attachments"]]
        return data


def _attachment(raw: Any) -> Any:
    if isinstance(raw, str):
        return {"path": raw}
    if isinstance(raw, dict) and "type" in raw:
        raw = dict(raw)
        raw["declared_type"] = raw.pop("type")
    return raw


class Policy(_Strict):
    """A policy record from ``data/synthetic-dataset/policies.json``."""

    policy_id: str = Field(min_length=1)
    product: str | None = None
    effective_from: dt.date
    effective_to: dt.date
    coverage: list[str]
    deductible_eur: float = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def _dates_ordered(self) -> Policy:
        if self.effective_to < self.effective_from:
            raise ValueError("effective_to is before effective_from")
        return self
