"""Shared agent interface: every specialist returns evidences plus a timed status."""

import re
import time
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from vericlaim.models import ClaimInput, ErrorState, Evidence, StageError

# vision_model_unavailable: the image agent received photos but no vision model could run.
AgentStatusValue = Literal["ok", "failed", "skipped", "vision_model_unavailable"]


class AgentStatus(BaseModel):
    """Per-agent execution status, kept observable for the report."""

    agent: str
    status: AgentStatusValue
    detail: str = ""
    duration_ms: float = 0.0
    errors: list[StageError] = Field(default_factory=list)
    # agent-specific timings for trace.json (e.g. image: model load vs per-image inference)
    metrics: dict[str, Any] = Field(default_factory=dict)


class AgentResult(BaseModel):
    """Evidences produced by one agent and its status."""

    evidences: list[Evidence] = Field(default_factory=list)
    status: AgentStatus


@dataclass
class AgentOutcome:
    """What an agent's `_run` returns before timing is added."""

    evidences: list[Evidence] = field(default_factory=list)
    status: AgentStatusValue = "ok"
    detail: str = ""
    errors: list[StageError] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


class Agent(ABC):
    """Base class: times `_run` and turns unexpected exceptions into a failed status."""

    name: str = "agent"

    def run(self, claim: ClaimInput) -> AgentResult:
        """Run the agent on a claim; never raises."""
        start = time.perf_counter()
        try:
            outcome = self._run(claim)
        except Exception as exc:  # the orchestrator must always reach the end of the graph
            outcome = AgentOutcome(
                status="failed",
                detail=f"unexpected error: {exc!r}",
                errors=[StageError(state=ErrorState.EXTRACTION_FAILED, detail=repr(exc), source=self.name)],
            )
        status = AgentStatus(
            agent=self.name,
            status=outcome.status,
            detail=outcome.detail,
            duration_ms=round((time.perf_counter() - start) * 1000, 2),
            errors=outcome.errors,
            metrics=outcome.metrics,
        )
        return AgentResult(evidences=outcome.evidences, status=status)

    @abstractmethod
    def _run(self, claim: ClaimInput) -> AgentOutcome:
        """Produce evidences for the claim."""


def slugify(text: str) -> str:
    """Make an evidence-id-safe slug: lowercase ASCII letters, digits and hyphens."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-") or "item"


def claim_ref(claim: ClaimInput, pointer_a: str, pointer_b: str) -> str:
    """Build a `source_ref` into the claim file for format A or B."""
    if claim.source_format == "A":
        return f"{claim.source_file or 'claim.json'}#{pointer_a}"
    return f"{claim.source_file or 'claims.json'}#{claim.claim_id}{pointer_b}"
