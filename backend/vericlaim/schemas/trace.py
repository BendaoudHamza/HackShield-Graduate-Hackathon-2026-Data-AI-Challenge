"""Per-claim trace models: steps, latency, LLM usage (tokens, cost) and error states."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from vericlaim.schemas.common import ErrorState, NonEmptyStr, StrictModel

StepStatus = Literal["ok", "failed", "timeout", "skipped"]
"""Outcome of one pipeline step."""


class LLMUsage(StrictModel):
    """Token usage and estimated cost of the LLM calls made during one step."""

    model: NonEmptyStr
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)

    @property
    def total_tokens(self) -> int:
        """Prompt plus completion tokens."""
        return self.prompt_tokens + self.completion_tokens


class TraceStep(StrictModel):
    """One step of the pipeline (usually one agent run)."""

    name: NonEmptyStr = Field(description="Step name, e.g. 'agent.image' or 'guardrails'.")
    status: StepStatus
    started_at: datetime
    latency_ms: float = Field(ge=0)
    attempts: int = Field(default=1, ge=1, description="1 + number of retries.")
    used_fallback: bool = False
    usage: LLMUsage | None = None
    error_state: ErrorState | None = None
    message: str | None = Field(default=None, description="Short, secret-free explanation.")

    @model_validator(mode="after")
    def _failed_steps_explain(self) -> TraceStep:
        """A failed or timed-out step must carry a message."""
        if self.status in ("failed", "timeout") and not self.message:
            raise ValueError(f"a '{self.status}' step requires a message")
        return self


class ClaimTrace(StrictModel):
    """Full trace of one claim run."""

    trace_id: NonEmptyStr
    claim_id: NonEmptyStr
    started_at: datetime
    finished_at: datetime | None = None
    steps: list[TraceStep] = Field(default_factory=list)

    @property
    def duration_ms(self) -> float | None:
        """End-to-end wall-clock duration (steps run in parallel, so not their sum)."""
        if self.finished_at is None:
            return None
        return (self.finished_at - self.started_at).total_seconds() * 1000

    @property
    def total_cost_usd(self) -> float:
        """Sum of the LLM cost of all steps."""
        return sum(s.usage.cost_usd for s in self.steps if s.usage)

    @property
    def total_tokens(self) -> int:
        """Sum of the LLM tokens of all steps."""
        return sum(s.usage.total_tokens for s in self.steps if s.usage)

    @property
    def used_fallback(self) -> bool:
        """True if any step used its deterministic fallback."""
        return any(s.used_fallback for s in self.steps)

    @property
    def error_states(self) -> list[ErrorState]:
        """Error states raised by the steps, in order, without duplicates."""
        return list(dict.fromkeys(s.error_state for s in self.steps if s.error_state))
