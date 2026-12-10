"""Fraud signals computed from structured evidence.

Each signal is a pure function over the evidence store and policy facts. A signal
never concludes fraud: it reports whether it fired, with what strength, which evidence
identifiers it rests on, and a human-readable explanation. The aggregator turns the
weighted signals into a review score.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class FraudSignal(BaseModel):
    """One weighted, explainable fraud indicator."""

    model_config = ConfigDict(extra="forbid")

    signal_id: str
    triggered: bool
    strength: float = Field(ge=0.0, le=1.0)
    weight: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str

    @property
    def contribution(self) -> float:
        return round(self.weight * self.strength, 4) if self.triggered else 0.0


AMOUNT_WEIGHT = 0.35
SEVERITY_WEIGHT = 0.20
CIRCUMSTANCES_WEIGHT = 0.15
BACKDATING_WEIGHT = 0.20
REPORT_DELAY_WEIGHT = 0.10
ZONE_WEIGHT = 0.20
