"""Final output of the pipeline for one claim."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from vericlaim.schemas.analysis import Contradiction, FraudSignal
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
    contradictions: list[Contradiction] = Field(
        default_factory=list, description="Structured consistency findings (cited evidences)."
    )
    fraud_signals: list[FraudSignal] = Field(
        default_factory=list, description="Structured fraud signals (weight, cited evidences)."
    )
    arbiter_method: Literal["llm", "rules"] | None = Field(
        default=None, description="Who produced the decision before guardrails."
    )
    rule_decision: Decision | None = Field(
        default=None, description="Rule-based reference decision (audit of the LLM arbiter)."
    )
    guardrails_applied: list[str] = Field(
        default_factory=list, description="Codes of the guardrails that changed the decision."
    )
    letter_method: Literal["template", "llm"] | None = None

    @property
    def final_route(self) -> Route:
        """Route of the decision; ``human_review`` when no valid decision could be produced."""
        return self.decision.route if self.decision else "human_review"
