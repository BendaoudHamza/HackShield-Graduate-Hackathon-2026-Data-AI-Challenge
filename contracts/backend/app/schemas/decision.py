"""Schémas de sortie du système : décision finale et revue humaine.

Décision canonique : COVERED | NOT_COVERED | HUMAN_REVIEW.
Routage : automatic | human_review | fraud_review.
Conformité avec RESULTS_EXPECTATIONS.md : claim_id, decision, route,
fraud_score, fraud_signals, eligible_amount_eur, citations, confidence,
needs_human_review, explanation.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class FraudFactor(BaseModel):
    """Un facteur ayant influencé le score de fraude (explicabilité ML)."""

    feature: str
    label: str
    impact: float  # contribution signée approximative, en points de score 0-100
    direction: Literal["up", "down"]
    detail: str


class DecisionOutput(BaseModel):
    """Décision traçable et vérifiable produite par l'arbitre."""

    claim_id: str
    decision: Literal["COVERED", "NOT_COVERED", "HUMAN_REVIEW"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float = Field(ge=0.0, le=100.0)  # 0-100 (usage UI/rapport)
    fraud_signals: list[str] = Field(default_factory=list)
    fraud_factors: list[FraudFactor] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool = False
    explanation: str
    justification: str = ""
    missing_info: list[str] = Field(default_factory=list)
    anomalies: list[str] = Field(default_factory=list)
    consistency_status: str = "consistent"
    letter: str = ""
    engine: Literal["arbiter", "human"] = "arbiter"
    error_state: str | None = None


class ReviewInput(BaseModel):
    """Action d'un ajusteur humain sur un dossier en revue."""

    action: Literal["approve_covered", "reject_not_covered", "request_info"]
    comment: str = Field(min_length=5, max_length=4000)
    reviewer: str = ""


class ClaimOut(BaseModel):
    """Résumé d'un dossier pour les listes."""

    claim_id: str
    policy_id: str
    status: str
    decision: str | None
    route: str | None
    fraud_score: float | None
    confidence: float | None
    error_state: str | None
    processing_ms: int | None
    created_at: str
    updated_at: str
    review_decision: str | None = None
    reviewed_by: str | None = None
    nb_documents: int = 0


class StatsOut(BaseModel):
    """Indicateurs de performance pour le dashboard."""

    total_claims: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    by_decision: dict[str, int] = Field(default_factory=dict)
    avg_fraud_score: float = 0.0
    high_risk_claims: int = 0
    human_review_rate: float = 0.0
    avg_processing_ms: int = 0
    p95_processing_ms: int = 0
    citation_validity_rate: float = 1.0
    automated_rate: float = 0.0


def to_claim_out(claim: Any, nb_documents: int = 0) -> ClaimOut:
    """Convertit un modèle ORM en schéma de sortie."""
    return ClaimOut(
        claim_id=claim.claim_id,
        policy_id=claim.policy_id,
        status=claim.status,
        decision=claim.decision,
        route=claim.route,
        fraud_score=claim.fraud_score,
        confidence=claim.confidence,
        error_state=claim.error_state,
        processing_ms=claim.processing_ms,
        created_at=claim.created_at.isoformat() if claim.created_at else "",
        updated_at=claim.updated_at.isoformat() if claim.updated_at else "",
        review_decision=claim.review_decision,
        reviewed_by=claim.reviewed_by,
        nb_documents=nb_documents,
    )
