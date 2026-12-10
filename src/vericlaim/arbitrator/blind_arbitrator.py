"""Strictly Blind Arbitrator reading ONLY validated EvidenceStore and PolicyClauses."""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field

from vericlaim.arbitrator.citation_validator import CitationValidator
from vericlaim.config import Settings, get_settings
from vericlaim.llm.client import LiteLLMClient, LLMUnavailableError
from vericlaim.schemas.claim_input import ErrorState
from vericlaim.schemas.decision import (
    CitationValidationResult,
    CoverageDecision,
    DecisionOutput,
    FraudRiskLevel,
    PolicyClause,
    RouteDecision,
    StageTelemetry,
)
from vericlaim.schemas.evidence_store import ConsistencyStatus, EvidenceStore, SourceType


class LLMArbitratorDraft(BaseModel):
    """Structured output returned by LLM inside BlindArbitrator."""

    decision: CoverageDecision
    route: RouteDecision
    eligible_amount_eur: float | None = Field(default=None, ge=0.0)
    citations: list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool
    explanation: str


def _find_attr(store: EvidenceStore, key: str) -> Any:
    for item in store.evidences:
        if key in item.attributes and item.attributes[key] is not None:
            return item.attributes[key]
    return None


def _derive_fraud_risk(store: EvidenceStore, *, threshold: float) -> FraudRiskLevel:
    if store.fraud.score >= threshold:
        return FraudRiskLevel.HIGH
    joined_signals = " ".join(store.fraud.signals).lower()
    if "insuffisantes" in joined_signals or "absence de preuve" in joined_signals:
        return FraudRiskLevel.UNKNOWN
    return FraudRiskLevel.LOW


def _deterministic_arbitrate(
    store: EvidenceStore,
    clauses: list[PolicyClause],
    *,
    fraud_threshold: float,
) -> DecisionOutput:
    """Grounded deterministic arbitration using ONLY EvidenceStore and PolicyClauses."""
    clause_ids = {c.clause_id for c in clauses}
    ev_ids = store.evidence_ids()
    fraud_risk = _derive_fraud_risk(store, threshold=fraud_threshold)

    incident_type = str(_find_attr(store, "incident_type") or "collision")
    coverage = _find_attr(store, "coverage") or []
    coverage_list = [str(c) for c in coverage] if isinstance(coverage, list) else []
    deductible = float(_find_attr(store, "deductible_eur") or 0.0)
    policy_active = _find_attr(store, "policy_active_on_incident_date")

    pdf_items = [e for e in store.evidences if e.source_type == SourceType.PDF]
    image_items = [e for e in store.evidences if e.source_type == SourceType.IMAGE]
    audio_items = [e for e in store.evidences if e.source_type == SourceType.AUDIO]
    estimate_amount = next(
        (float(e.attributes["amount_eur"]) for e in pdf_items if "amount_eur" in e.attributes),
        None,
    )

    base_ev_citations: list[str] = [
        eid
        for eid in (
            "ev-form-incident-date",
            "ev-form-incident-type",
            "ev-policy-coverage",
            "ev-policy-effective-dates",
        )
        if eid in ev_ids
    ]
    for e in pdf_items[:2] + image_items[:2] + audio_items[:2]:
        if e.evidence_id not in base_ev_citations:
            base_ev_citations.append(e.evidence_id)

    # 1. Policy exclusion / uncovered peril gate (Clause C-02 / C-01).
    # Evaluated before fraud escalation so excluded perils decline cleanly (low risk).
    if incident_type == "mechanical_failure" or (
        incident_type == "collision" and "collision_damage" not in coverage_list
    ):
        citations = list(base_ev_citations)
        if "C-02" in clause_ids and incident_type == "mechanical_failure":
            citations.append("C-02")
        elif "C-01" in clause_ids:
            citations.append("C-01")
        return DecisionOutput(
            claim_id=store.claim_id,
            decision=CoverageDecision.NOT_COVERED,
            route=RouteDecision.AUTOMATIC,
            fraud_score=store.fraud.score,
            fraud_risk=FraudRiskLevel.LOW,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=0.0,
            citations=citations,
            confidence=0.95,
            needs_human_review=False,
            explanation=(
                f"Sinistre non couvert : l'incident declare ({incident_type}) est exclu de la "
                f"garantie active ({', '.join(coverage_list) or 'aucune'}) selon la clause C-02."
            ),
        )

    # 2. Out-of-policy period check (Clause C-01; escalated only if fraud risk is HIGH)
    if policy_active is False and fraud_risk != FraudRiskLevel.HIGH:
        citations = list(base_ev_citations)
        if "C-01" in clause_ids:
            citations.append("C-01")
        return DecisionOutput(
            claim_id=store.claim_id,
            decision=CoverageDecision.NOT_COVERED,
            route=RouteDecision.AUTOMATIC,
            fraud_score=store.fraud.score,
            fraud_risk=fraud_risk,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=0.0,
            citations=citations,
            confidence=0.94,
            needs_human_review=False,
            explanation=(
                "Sinistre non couvert : la date d'incident declaree se situe hors de la "
                "periode d'effet de la police (Clause C-01)."
            ),
        )

    # 3. High fraud risk (>= fraud_threshold) -> Fraud Review (Clause C-04)
    if fraud_risk == FraudRiskLevel.HIGH:
        citations = list(base_ev_citations)
        for cid in ("C-01", "C-04"):
            if cid in clause_ids and cid not in citations:
                citations.append(cid)
        issues_txt = "; ".join(store.consistency.issues) or "; ".join(store.fraud.signals)
        return DecisionOutput(
            claim_id=store.claim_id,
            decision=CoverageDecision.UNDETERMINED,
            route=RouteDecision.FRAUD_REVIEW,
            fraud_score=store.fraud.score,
            fraud_risk=FraudRiskLevel.HIGH,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=None,
            citations=citations,
            confidence=0.84,
            needs_human_review=True,
            explanation=(
                "Dossier oriente en revue fraude suite a des contradictions materielles "
                f"({issues_txt}). Conformement a la clause C-04, ces signaux ne constituent "
                "pas une preuve de fraude et requierent une verification humaine."
            ),
        )

    # 4. Missing evidence, ambiguous state, or below-threshold anomaly -> Human Review (Clause C-03)
    if (
        store.consistency.status in {ConsistencyStatus.AMBIGUOUS, ConsistencyStatus.INCONSISTENT}
        or estimate_amount is None
        or not image_items
    ):
        citations = list(base_ev_citations)
        if "C-03" in clause_ids and "C-03" not in citations:
            citations.append("C-03")
        issues_txt = "; ".join(store.consistency.issues) or "Pieces justificatives incompletes."
        return DecisionOutput(
            claim_id=store.claim_id,
            decision=CoverageDecision.UNDETERMINED,
            route=RouteDecision.HUMAN_REVIEW,
            fraud_score=store.fraud.score,
            fraud_risk=FraudRiskLevel.UNKNOWN if estimate_amount is None else fraud_risk,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=None,
            citations=citations,
            confidence=0.72,
            needs_human_review=True,
            explanation=(
                f"Revue humaine requise ({issues_txt}). Conformement a la clause C-03, "
                "l'absence de preuve ou un ecart isole sous le seuil ne prouve pas une fraude "
                "et empeche une decision automatique."
            ),
        )

    # 5. Covered collision with consistent evidence & deductible applied (C-01, C-05)
    eligible = round(max(0.0, estimate_amount - deductible), 2)
    citations = list(base_ev_citations)
    for cid in ("C-01", "C-05"):
        if cid in clause_ids and cid not in citations:
            citations.append(cid)
    return DecisionOutput(
        claim_id=store.claim_id,
        decision=CoverageDecision.COVERED,
        route=RouteDecision.AUTOMATIC,
        fraud_score=store.fraud.score,
        fraud_risk=FraudRiskLevel.LOW,
        fraud_signals=store.fraud.signals,
        eligible_amount_eur=eligible,
        citations=citations,
        confidence=0.92,
        needs_human_review=False,
        explanation=(
            f"Collision couverte (Clause C-01). Le montant eligible est le devis de "
            f"{estimate_amount:.0f} EUR moins la franchise de {deductible:.0f} EUR "
            f"(Clause C-05), soit {eligible:.0f} EUR."
        ),
    )


class BlindArbitrator:
    """Produces final traceable decisions from EvidenceStore and PolicyClauses ONLY."""

    def __init__(
        self,
        *,
        llm_client: LiteLLMClient | None = None,
        validator: CitationValidator | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.llm_client = llm_client or LiteLLMClient(self.settings)
        self.validator = validator or CitationValidator()

    async def arbitrate(
        self,
        evidence_store: EvidenceStore,
        clauses: list[PolicyClause],
    ) -> tuple[
        DecisionOutput,
        CitationValidationResult,
        int,
        list[StageTelemetry],
        ErrorState | None,
    ]:
        """Arbitrate strictly from EvidenceStore + Clauses; enforce 3-level citation checks."""
        start = time.perf_counter()
        telemetry: list[StageTelemetry] = []
        retries = 0

        if self.llm_client.is_enabled:
            clauses_block = "\n\n".join(f"[{c.clause_id}] {c.title}: {c.text}" for c in clauses)
            store_json = evidence_store.model_dump_json(indent=2, exclude_none=True)
            feedback = ""
            max_attempts = 1 + self.settings.max_arbitrator_retries

            for attempt in range(max_attempts):
                try:
                    draft, stats = await self.llm_client.complete_structured(
                        system_prompt=(
                            "Tu es l'arbitre aveugle de VeriClaim. Tu ne dois raisonner QUE sur "
                            "l'EvidenceStore valide et les clauses fournies. "
                            "Chaque affirmation doit citer des evidence_id existants ('ev-*') et "
                            "des clauses existantes ('C-*'). "
                            "Ne jamais affirmer qu'une fraude est prouvee."
                        ),
                        user_prompt=(
                            f"EvidenceStore:\n{store_json}\n\n"
                            f"Clauses contractuelles:\n{clauses_block}\n\n"
                            f"{feedback}"
                        ),
                        response_model=LLMArbitratorDraft,
                    )
                    fraud_risk = _derive_fraud_risk(
                        evidence_store, threshold=self.settings.fraud_review_threshold
                    )
                    candidate = DecisionOutput(
                        claim_id=evidence_store.claim_id,
                        decision=draft.decision,
                        route=draft.route,
                        fraud_score=evidence_store.fraud.score,
                        fraud_risk=fraud_risk,
                        fraud_signals=evidence_store.fraud.signals,
                        eligible_amount_eur=draft.eligible_amount_eur,
                        citations=draft.citations,
                        confidence=draft.confidence,
                        needs_human_review=draft.needs_human_review,
                        explanation=draft.explanation,
                    )
                    validation = self.validator.validate(candidate, evidence_store, clauses)
                    telemetry.append(
                        StageTelemetry(
                            stage=f"blind_arbitrator_attempt_{attempt + 1}",
                            status="ok" if validation.valid else "citation_invalid",
                            latency_ms=stats.latency_ms,
                            prompt_tokens=stats.prompt_tokens,
                            completion_tokens=stats.completion_tokens,
                            cost_usd=stats.cost_usd,
                            used_llm=True,
                            routed_via=stats.routed_via or stats.model,
                            error_state=None if validation.valid else ErrorState.CITATION_INVALID,
                            detail=None if validation.valid else str(validation.model_dump()),
                        )
                    )
                    if validation.valid:
                        return candidate, validation, retries, telemetry, None
                    retries += 1
                    missing_all = validation.missing_evidence_ids + validation.missing_clause_ids
                    feedback = (
                        "ERREUR DE VALIDATION PRECEDENTE — CORRIGE STRICTEMENT :\n"
                        f"IDs manquants: {missing_all}\n"
                        f"Erreurs: {validation.grounding_errors}"
                    )
                except LLMUnavailableError:
                    break

            # If LLM ran out of valid retries, emit explicit CITATION_INVALID and fall back safely
            if retries > 0:
                fallback = _deterministic_arbitrate(
                    evidence_store,
                    clauses,
                    fraud_threshold=self.settings.fraud_review_threshold,
                )
                fallback.route = RouteDecision.HUMAN_REVIEW
                fallback.decision = CoverageDecision.UNDETERMINED
                fallback.needs_human_review = True
                fallback.eligible_amount_eur = None
                if "C-03" in {c.clause_id for c in clauses} and "C-03" not in fallback.citations:
                    fallback.citations.append("C-03")
                fallback.explanation = (
                    "Rejet explicite (citation_invalid) apres echec de validation LLM ; "
                    "dossier transmis en revue humaine."
                )
                val = self.validator.validate(fallback, evidence_store, clauses)
                return fallback, val, retries, telemetry, ErrorState.CITATION_INVALID

        # Deterministic grounded arbitration (offline or LLM fallback)
        decision = _deterministic_arbitrate(
            evidence_store,
            clauses,
            fraud_threshold=self.settings.fraud_review_threshold,
        )
        validation = self.validator.validate(decision, evidence_store, clauses)
        telemetry.append(
            StageTelemetry(
                stage="blind_arbitrator",
                status="ok" if validation.valid else "citation_invalid",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                used_llm=False,
                error_state=None if validation.valid else ErrorState.CITATION_INVALID,
            )
        )
        if not validation.valid:
            return decision, validation, retries, telemetry, ErrorState.CITATION_INVALID
        return decision, validation, retries, telemetry, None
