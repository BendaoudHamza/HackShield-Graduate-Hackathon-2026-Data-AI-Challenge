"""Decision output (results/example-decision.json) and ground-truth labels for evaluation."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .common import CoverageDecision, ErrorState, FraudRisk, Route


class Reason(BaseModel):
    """One step of the arbiter's reasoning. Must cite at least one evidence id."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(description="Rule that fired, e.g. 'R2_exclusion'.")
    statement: str
    evidence_ids: list[str] = Field(min_length=1)
    clause_ids: list[str] = Field(default_factory=list)


class Decision(BaseModel):
    """Superset of the format in RESULTS_EXPECTATIONS.md."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    decision: CoverageDecision
    route: Route
    fraud_score: float = Field(ge=0, le=1)
    fraud_risk: FraudRisk
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(description="Evidence ids (ev-*) followed by clause ids (C-*).")
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    explanation: str
    explanation_fr: str | None = None
    reasons: list[Reason] = Field(default_factory=list)
    error_states: list[ErrorState] = Field(default_factory=list)
    status_messages: list[str] = Field(default_factory=list)
    pipeline_version: str = "0.1.0"
    run_id: str | None = None


class CaseLabel(BaseModel):
    """Ground truth for one case. Same keys as data/synthetic-dataset/expected-results.json,
    plus optional fields used by the generated dev/hidden splits."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    coverage_decision: CoverageDecision
    route: Route
    fraud_risk: FraudRisk
    required_citations: list[str] = Field(default_factory=list)
    # --- optional, for generated splits ---
    eligible_amount_eur: float | None = None
    expected_error_states: list[ErrorState] = Field(default_factory=list)
    is_fraud_scenario: bool | None = Field(default=None, description="Ground truth for fraud P/R/F1.")
    expected_fields: dict[str, str | float | None] = Field(
        default_factory=dict,
        description="Extraction ground truth, e.g. {'quote_amount_eur': 1850, 'quote_date': '2026-11-18'}.",
    )
    scenario: str | None = Field(default=None, description="Generator scenario name, for per-scenario metrics.")
    perturbation: str | None = None
