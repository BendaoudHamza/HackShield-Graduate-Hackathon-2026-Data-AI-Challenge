"""Hybrid deterministic + bounded LLM weak-signal explainable fraud scorer."""

from __future__ import annotations

import time

from pydantic import BaseModel, Field

from vericlaim.auditor.consistency import AuditContext
from vericlaim.config import Settings, get_settings
from vericlaim.llm.client import LiteLLMClient, LLMUnavailableError
from vericlaim.schemas.decision import FraudRiskLevel, StageTelemetry
from vericlaim.schemas.evidence_store import EvidenceItem, FraudAssessment


class WeakFraudSignals(BaseModel):
    """Structured narrative weak-signal output strictly bounded by deterministic rules."""

    narrative_risk_delta: float = Field(ge=0.0, le=0.15)
    weak_signals: list[str] = Field(default_factory=list)


class FraudScorer:
    """Calculates an explainable fraud risk score in [0, 1] without accusing automatically."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def score(self, audit_ctx: AuditContext) -> tuple[FraudAssessment, FraudRiskLevel]:
        """Compute bounded deterministic fraud score, readable signals, and categorical risk."""
        if audit_ctx.excluded_by_policy:
            return (
                FraudAssessment(
                    score=0.08,
                    signals=[
                        "Sinistre hors garantie (Clause C-02) ; aucun signal de fraude detecte."
                    ],
                ),
                FraudRiskLevel.LOW,
            )

        risk_score = 0.08
        signals: list[str] = []

        if audit_ctx.estimate_predates_incident:
            weight = 0.48 if audit_ctx.estimate_predates_days >= 14 else 0.38
            risk_score += weight
            signals.append(
                f"Signal temporel : la date du devis est anterieure de "
                f"{audit_ctx.estimate_predates_days}j a la date du sinistre declaree "
                f"(+{weight:.2f})."
            )

        if audit_ctx.image_exif_predates_incident:
            risk_score += 0.50
            signals.append(
                "Signal EXIF : photo horodatee avant la date du sinistre declaree (+0.50)."
            )

        if audit_ctx.audio_date_mismatch:
            risk_score += 0.25
            signals.append(
                "Signal audio temporel : date vocale incoherente avec le formulaire (+0.25)."
            )
        if audit_ctx.audio_amount_mismatch:
            risk_score += 0.25
            signals.append("Signal audio financier : montant vocal divergent du dossier (+0.25).")
        if audit_ctx.audio_zone_mismatch:
            risk_score += 0.20
            signals.append("Signal audio spatial : zone decrite a l'oral incoherente (+0.20).")

        if audit_ctx.amount_mismatch_ratio >= 1.0:
            risk_score += 0.32
            signals.append(
                f"Signal montant : ecart majeur entre montant declare et devis "
                f"(ratio={audit_ctx.amount_mismatch_ratio:.2f}) (+0.32)."
            )
        elif audit_ctx.amount_mismatch_ratio > 0.25:
            risk_score += 0.20
            signals.append(
                f"Signal montant : ecart modere entre montant declare et devis "
                f"(ratio={audit_ctx.amount_mismatch_ratio:.2f}) (+0.20)."
            )

        if audit_ctx.severity_narrative_mismatch:
            risk_score += 0.14
            signals.append(
                "Signal gravite/recit : ampleur declaree elevee "
                "par rapport au dommage observe (+0.14)."
            )

        if audit_ctx.zone_mismatch:
            risk_score += 0.25
            signals.append("Signal coherence spatiale : zone endommagee incoherente (+0.25).")

        if audit_ctx.duplicate_image_reuse:
            risk_score += 0.50
            refs = ", ".join(audit_ctx.duplicate_image_claims) or "dossier existant"
            signals.append(
                f"Signal reutilisation photo (SHA-256/pHash) : image similaire deja soumise "
                f"({refs}) (+0.50)."
            )

        if audit_ctx.area_amount_discrepancy:
            risk_score += 0.12
            signals.append(
                "Signal surface/montant : dommages superficiels de faible surface "
                "pour un montant eleve (+0.12)."
            )

        if audit_ctx.prompt_injection_detected:
            risk_score += 0.52
            signals.append(
                "Signal integrite documentaire : tentative d'injection "
                "d'instructions detectee (+0.52)."
            )

        if audit_ctx.out_of_policy_period and not signals:
            signals.append(
                "Periode de validite depassee (Clause C-01) : non-couverture "
                "contractuelle sans indice de fraude."
            )

        return self._finalize_score(risk_score, signals, audit_ctx)

    def _finalize_score(
        self,
        risk_score: float,
        signals: list[str],
        audit_ctx: AuditContext,
    ) -> tuple[FraudAssessment, FraudRiskLevel]:
        bounded = round(min(1.0, max(0.0, risk_score)), 2)

        if bounded >= self.settings.fraud_review_threshold:
            if not any("ne constitue pas une preuve" in s for s in signals):
                signals.append(
                    "Note : un signal de fraude ne constitue pas une preuve ; "
                    "revue fraude humaine requise (Clause C-04)."
                )
            return FraudAssessment(score=bounded, signals=signals), FraudRiskLevel.HIGH

        if (
            audit_ctx.missing_repair_estimate
            or audit_ctx.no_damage_visible_on_images
            or bool(audit_ctx.specialist_errors)
        ):
            missing_signals = list(signals)
            if not any("absence de preuve" in s.lower() for s in missing_signals):
                missing_signals.append(
                    "Pieces justificatives incompletes ou qualite insuffisante ; "
                    "absence de preuve ne vaut pas fraude (Clause C-03)."
                )
            return (
                FraudAssessment(score=round(max(bounded, 0.22), 2), signals=missing_signals),
                FraudRiskLevel.UNKNOWN,
            )

        if not signals:
            signals = ["Aucune incoherence temporelle, financiere ou modale detectee."]
        return FraudAssessment(score=bounded, signals=signals), FraudRiskLevel.LOW

    async def score_async(
        self,
        audit_ctx: AuditContext,
        evidences: list[EvidenceItem],
        *,
        llm_client: LiteLLMClient | None = None,
    ) -> tuple[FraudAssessment, FraudRiskLevel, StageTelemetry]:
        """Compute deterministic score + optional bounded LLM weak signals via FreeLLMAPI."""
        start = time.perf_counter()
        base_assessment, base_risk = self.score(audit_ctx)

        if (
            llm_client is not None
            and llm_client.is_enabled
            and not audit_ctx.excluded_by_policy
            and not audit_ctx.out_of_policy_period
            and not audit_ctx.missing_repair_estimate
            and base_risk != FraudRiskLevel.HIGH
        ):
            try:
                facts = "\n".join(f"- [{e.evidence_id}] {e.claim}" for e in evidences)
                weak_out, stats = await llm_client.complete_structured(
                    system_prompt=(
                        "Tu es analyste fraude assurance. Evalue uniquement s'il existe des "
                        "signaux narratifs faibles (delta strictement entre 0.0 et 0.15). "
                        "N'accuse jamais de fraude."
                    ),
                    user_prompt=f"Faits extraits:\n{facts}",
                    response_model=WeakFraudSignals,
                )
                clamped_delta = min(0.15, max(0.0, weak_out.narrative_risk_delta))
                combined_score = base_assessment.score + clamped_delta
                combined_signals = [
                    s for s in base_assessment.signals if not s.startswith("Aucune incoherence")
                ] + [f"Signal faible LLM : {w}" for w in weak_out.weak_signals[:2]]

                final_assessment, final_risk = self._finalize_score(
                    combined_score, combined_signals, audit_ctx
                )
                return (
                    final_assessment,
                    final_risk,
                    StageTelemetry(
                        stage="fraud_scorer",
                        status="ok",
                        latency_ms=(time.perf_counter() - start) * 1000.0,
                        prompt_tokens=stats.prompt_tokens,
                        completion_tokens=stats.completion_tokens,
                        cost_usd=stats.cost_usd,
                        used_llm=True,
                        routed_via=stats.routed_via or stats.model,
                    ),
                )
            except LLMUnavailableError:
                pass

        return (
            base_assessment,
            base_risk,
            StageTelemetry(
                stage="fraud_scorer",
                status="ok",
                latency_ms=(time.perf_counter() - start) * 1000.0,
                used_llm=False,
            ),
        )
