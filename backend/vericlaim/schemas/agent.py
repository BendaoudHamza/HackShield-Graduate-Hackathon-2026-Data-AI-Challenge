"""Agent I/O contract: what every agent returns, and the classified attachments.

Agents never mutate the EvidenceStore. Each one returns an :class:`AgentOutput`; the
orchestrator merges all outputs, checks id uniqueness and validates the final store.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from vericlaim.schemas.common import AttachmentType, NonEmptyStr, StrictModel
from vericlaim.schemas.evidence import Evidence
from vericlaim.schemas.result import ErrorRecord

FileKind = Literal[
    "damage_photo",
    "repair_estimate",
    "police_report",
    "other_document",
    "audio",
    "unknown",
]
"""Business role of an attachment, decided by the classifier."""


class AgentOutput(StrictModel):
    """Result of one agent run: evidences it established and errors it raised."""

    agent: NonEmptyStr = Field(description="Agent name, e.g. 'agent.form'.")
    evidences: list[Evidence] = Field(default_factory=list)
    errors: list[ErrorRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> AgentOutput:
        """An agent must not emit the same evidence id twice."""
        counts = Counter(e.evidence_id for e in self.evidences)
        duplicates = sorted(i for i, n in counts.items() if n > 1)
        if duplicates:
            raise ValueError(f"{self.agent}: duplicate evidence_id {duplicates}")
        return self

    @property
    def ok(self) -> bool:
        """True when the agent raised no error."""
        return not self.errors


class ClassifiedFile(StrictModel):
    """One attachment after classification."""

    name: NonEmptyStr = Field(description="File name as listed in the claim.")
    path: Path = Field(description="Resolved path (never returned by the API).")
    exists: bool
    attachment_type: AttachmentType | None = Field(
        default=None, description="Technical type detected from the extension."
    )
    declared_type: AttachmentType | None = None
    kind: FileKind = "unknown"
    raster: bool = Field(
        default=False, description="True for bitmap images a vision model can read."
    )
    size_bytes: int | None = Field(default=None, ge=0)
