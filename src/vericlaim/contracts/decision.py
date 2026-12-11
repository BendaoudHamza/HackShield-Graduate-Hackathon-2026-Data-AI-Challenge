"""Decision contract: the output of one claim assessment."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class DecisionKind(str, Enum):
    """The coverage determination."""

    COVERED = "covered"
    NOT_COVERED = "not_covered"
    UNDETERMINED = "undetermined"


class Route(str, Enum):
    """Where the claim goes after assessment."""

    AUTOMATIC = "automatic"
    HUMAN_REVIEW = "human_review"
    FRAUD_REVIEW = "fraud_review"


class FraudSignalView(BaseModel):
    """One fraud signal as exposed in a decision."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    weight: float
    strength: float
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str


class ClaimDecision(BaseModel):
    """The complete, traceable decision for one claim."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    decision: DecisionKind
    route: Route
    fraud_score: float = Field(ge=0.0, le=1.0)
    fraud_status: str = "assessable"
    fraud_signals: list[FraudSignalView] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool = False
    explanation: str
    decision_basis: str = "arbiter"
    policy_id: str | None = None
    letter: str | None = None
    timings_ms: dict[str, float] = Field(default_factory=dict)
    token_usage: dict[str, int] = Field(default_factory=dict)
