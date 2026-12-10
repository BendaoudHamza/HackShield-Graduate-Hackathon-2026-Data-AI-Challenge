"""Shared base models, closed vocabularies and identifier formats used by every schema."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

#: Regex of an evidence identifier, as fixed by ``contracts/evidence-store.schema.json``.
EVIDENCE_ID_PATTERN = r"^ev-[a-z0-9-]+$"

#: Regex of a contract clause identifier (``C-01`` ... ``C-99``).
CLAUSE_ID_PATTERN = r"^C-\d{2}$"

EvidenceId = Annotated[str, StringConstraints(pattern=EVIDENCE_ID_PATTERN)]
"""An evidence identifier such as ``ev-form-incident-date``."""

ClauseId = Annotated[str, StringConstraints(pattern=CLAUSE_ID_PATTERN)]
"""A contract clause identifier such as ``C-01``."""

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
"""A string that is not empty once surrounding whitespace is removed."""

# --- Closed vocabularies ----------------------------------------------------------------------

SourceType = Literal["form", "image", "pdf", "audio", "contract"]
"""Origin of an evidence (enum of the official EvidenceStore schema)."""

AttachmentType = Literal["image", "pdf", "text", "audio"]
"""Type of an attached file, as declared by the claimant or detected by the classifier."""

ConsistencyStatus = Literal["consistent", "ambiguous", "inconsistent"]
"""Result of the cross-source consistency check (enum of the official schema)."""

CoverageDecision = Literal["covered", "not_covered", "undetermined"]
"""Coverage outcome of a claim."""

Route = Literal["automatic", "human_review", "fraud_review"]
"""Where the claim goes after arbitration."""

FraudRisk = Literal["low", "medium", "high", "unknown"]
"""Qualitative fraud risk level."""

ErrorState = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]
"""Explicit error states of the pipeline (see ``docs/error-states.md``)."""


class RawModel(BaseModel):
    """Base for models that parse **external input files** (claims, policies, labels).

    Unknown fields are ignored so that extra metadata in a data file never blocks a claim;
    surrounding whitespace is stripped from strings.
    """

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True, frozen=False)


class StrictModel(BaseModel):
    """Base for models **produced by VeriClaim** (canonical claim, evidences, decisions, traces).

    Unknown fields are rejected, so a typo or a hallucinated field in an LLM structured output
    fails validation instead of being silently dropped.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
