"""Final output of the pipeline for one claim."""

from __future__ import annotations

from pydantic import Field

from vericlaim.schemas.common import ErrorState, NonEmptyStr, Route, StrictModel
from vericlaim.schemas.decision import Decision, Letter
from vericlaim.schemas.evidence import EvidenceStore
from vericlaim.schemas.trace import ClaimTrace


class ErrorRecord(StrictModel):
    """An explicit, observable error raised while processing a claim."""

    state: ErrorState
    source: NonEmptyStr = Field(description="Agent or step that raised it, e.g. 'agent.intake'.")
    message: NonEmptyStr = Field(description="Short, secret-free explanation.")


class ClaimResult(StrictModel):
    """Everything VeriClaim returns for one claim."""

    claim_id: NonEmptyStr
    evidence_store: EvidenceStore | None = Field(
        default=None, description="None when the input was rejected before extraction."
    )
    decision: Decision | None = None
    letter: Letter | None = None
    errors: list[ErrorRecord] = Field(default_factory=list)
    trace: ClaimTrace

    @property
    def final_route(self) -> Route:
        """Route of the decision; ``human_review`` when no valid decision could be produced."""
        return self.decision.route if self.decision else "human_review"
