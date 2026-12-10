"""Claim input models: the two raw file formats of the starter kit and the canonical ``Claim``.

The starter kit ships two claim formats:

* ``data/sample-claim/claim.json``: one claim, policy embedded, typed attachments;
* ``data/synthetic-dataset/claims.json`` + ``policies.json``: claims reference a policy by id
  and list attachments as plain paths.

Both are parsed by permissive ``Raw*`` models, then converted to one canonical :class:`Claim`
consumed by the rest of the pipeline.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from vericlaim.schemas.common import AttachmentType, NonEmptyStr, RawModel, StrictModel

# --- Raw format 1: data/sample-claim/claim.json ------------------------------------------------


class RawSampleIncident(RawModel):
    """``incident`` block of the sample claim file."""

    date: dt.date
    location: str | None = None
    description: str
    estimated_amount_eur: float | None = Field(default=None, ge=0)


class RawSamplePolicy(RawModel):
    """``policy`` block embedded in the sample claim file."""

    policy_id: str
    coverage: str
    deductible_eur: float = Field(ge=0)


class RawSampleAttachment(RawModel):
    """One typed attachment of the sample claim file."""

    type: AttachmentType | None = None
    path: str


class RawSampleClaim(RawModel):
    """Whole ``data/sample-claim/claim.json`` document."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    declared_at: dt.datetime | None = None
    incident: RawSampleIncident
    policy: RawSamplePolicy
    attachments: list[RawSampleAttachment] = Field(default_factory=list)


# --- Raw format 2: data/synthetic-dataset/claims.json + policies.json --------------------------


class RawSyntheticIncident(RawModel):
    """``incident`` block of a synthetic claim record."""

    date: dt.date
    type: str | None = None
    description: str


class RawSyntheticClaim(RawModel):
    """One record of ``data/synthetic-dataset/claims.json``."""

    claim_id: str
    policy_id: str
    incident: RawSyntheticIncident
    estimated_amount_eur: float | None = Field(default=None, ge=0)
    attachments: list[str] = Field(default_factory=list)
    reported_by: str | None = None


# --- Canonical models ---------------------------------------------------------------------------


class Policy(StrictModel):
    """An insurance policy (one record of ``policies.json`` or the sample's embedded policy)."""

    policy_id: NonEmptyStr
    product: str | None = None
    effective_from: dt.date | None = None
    effective_to: dt.date | None = None
    coverage: list[str] = Field(
        default_factory=list,
        description="Coverage codes as written in the source (e.g. 'collision_damage').",
    )
    deductible_eur: float = Field(ge=0)

    @model_validator(mode="after")
    def _check_period(self) -> Policy:
        """Reject a policy whose end date is before its start date."""
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not be earlier than effective_from")
        return self

    def is_active_on(self, day: dt.date) -> bool | None:
        """Return whether the policy covers ``day``; ``None`` when the period is unknown."""
        if self.effective_from is None or self.effective_to is None:
            return None
        return self.effective_from <= day <= self.effective_to


class Attachment(StrictModel):
    """A file attached to a claim. ``path`` is relative to :attr:`Claim.source_dir`."""

    path: NonEmptyStr
    declared_type: AttachmentType | None = Field(
        default=None, description="Type declared in the claim file; None = to be classified."
    )


class Incident(StrictModel):
    """What happened, as declared by the claimant."""

    date: dt.date
    type: str | None = Field(default=None, description="e.g. 'collision', 'mechanical_failure'.")
    description: NonEmptyStr
    location: str | None = None


class Claim(StrictModel):
    """Canonical claim consumed by every agent, whatever the source file format."""

    claim_id: NonEmptyStr
    domain: Literal["auto"] = "auto"
    declared_at: dt.datetime | None = None
    incident: Incident
    estimated_amount_eur: float | None = Field(default=None, ge=0)
    policy_id: NonEmptyStr
    policy: Policy | None = Field(
        default=None, description="Resolved policy; None when the policy id was not found."
    )
    attachments: list[Attachment] = Field(default_factory=list)
    reported_by: str | None = None
    source_dir: Path | None = Field(
        default=None, description="Directory against which attachment paths are resolved."
    )

    @model_validator(mode="after")
    def _check_policy_id(self) -> Claim:
        """The resolved policy must be the one the claim refers to."""
        if self.policy is not None and self.policy.policy_id != self.policy_id:
            raise ValueError(
                f"policy.policy_id ({self.policy.policy_id}) != policy_id ({self.policy_id})"
            )
        return self

    def attachment_paths(self) -> list[Path]:
        """Return attachment paths resolved against :attr:`source_dir` (unchanged if unset)."""
        base = self.source_dir
        return [(base / a.path) if base else Path(a.path) for a in self.attachments]

    @classmethod
    def from_sample(cls, data: Mapping[str, Any], source_dir: Path | None = None) -> Claim:
        """Build a claim from the ``data/sample-claim/claim.json`` format.

        Args:
            data: Parsed JSON document.
            source_dir: Folder of the claim file (attachments are relative to it).

        Raises:
            pydantic.ValidationError: If the document does not match the format.
        """
        raw = RawSampleClaim.model_validate(data)
        return cls(
            claim_id=raw.claim_id,
            domain=raw.domain,
            declared_at=raw.declared_at,
            incident=Incident(
                date=raw.incident.date,
                description=raw.incident.description,
                location=raw.incident.location,
            ),
            estimated_amount_eur=raw.incident.estimated_amount_eur,
            policy_id=raw.policy.policy_id,
            policy=Policy(
                policy_id=raw.policy.policy_id,
                coverage=[raw.policy.coverage],
                deductible_eur=raw.policy.deductible_eur,
            ),
            attachments=[Attachment(path=a.path, declared_type=a.type) for a in raw.attachments],
            source_dir=source_dir,
        )

    @classmethod
    def from_synthetic(
        cls,
        record: Mapping[str, Any],
        policies: Iterable[Mapping[str, Any] | Policy] = (),
        source_dir: Path | None = None,
    ) -> Claim:
        """Build a claim from one ``claims.json`` record and the ``policies.json`` list.

        Args:
            record: One parsed claim record.
            policies: Known policies; the one matching ``policy_id`` is attached, if any.
            source_dir: Folder of ``claims.json`` (attachments are relative to it).

        Raises:
            pydantic.ValidationError: If the record or a policy does not match the format.
        """
        raw = RawSyntheticClaim.model_validate(record)
        parsed = [p if isinstance(p, Policy) else Policy.model_validate(p) for p in policies]
        policy = next((p for p in parsed if p.policy_id == raw.policy_id), None)
        return cls(
            claim_id=raw.claim_id,
            incident=Incident(
                date=raw.incident.date,
                type=raw.incident.type,
                description=raw.incident.description,
            ),
            estimated_amount_eur=raw.estimated_amount_eur,
            policy_id=raw.policy_id,
            policy=policy,
            attachments=[Attachment(path=p) for p in raw.attachments],
            reported_by=raw.reported_by,
            source_dir=source_dir,
        )
