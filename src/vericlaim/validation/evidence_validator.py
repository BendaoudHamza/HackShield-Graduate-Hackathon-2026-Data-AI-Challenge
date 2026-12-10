"""Couche de validation déterministe finale pour l'architecture multi-agent (propriété Yassir)."""

import json
import logging

from vericlaim.analysis.validator import AgentOutputValidationError, validate_agent_output
from vericlaim.schemas.agent_contracts import (
    AgentExecutionContext,
    FinalAnalysisResult,
    GeneratorOutput,
    ReflectionOutput,
)
from vericlaim.schemas.analysis import AgentExecutionMetrics, ConsistencyAnalysisResult
from vericlaim.schemas.evidence import ConsistencyReport, EvidenceStore, FraudAssessment

logger = logging.getLogger(__name__)


class EvidenceValidator:
    """Validateur déterministe contrôlant les sorties Generator, Reflection et finales."""

    def validate_generator_output(
        self,
        output: GeneratorOutput,
        *,
        store: EvidenceStore,
        tool_calls_used: list[str] | None = None,
    ) -> ConsistencyAnalysisResult:
        """Valide un GeneratorOutput via les règles déterministes existantes."""
        if output.claim_id != store.claim_id:
            raise AgentOutputValidationError(
                "invalid_input",
                f"Incohérence claim_id : generator={output.claim_id} vs store={store.claim_id}.",
                source_ref=store.claim_id,
            )
        payload = json.dumps(
            {
                "incident_category": output.incident_category,
                "relevance_assessments": [r.model_dump() for r in output.relevance_assessments],
                "consistency_findings": [f.model_dump() for f in output.consistency_findings],
                "limitations": list(output.limitations),
            },
            ensure_ascii=False,
        )
        return validate_agent_output(
            payload,
            store=store,
            tool_calls_used=list(tool_calls_used or []),
        )

    def validate_reflection_output(
        self,
        output: ReflectionOutput,
        *,
        store: EvidenceStore,
    ) -> None:
        """Vérifie qu'aucune critique n'invente un evidence_id et valide toute correction."""
        if output.claim_id != store.claim_id:
            raise AgentOutputValidationError(
                "invalid_input",
                f"Incohérence claim_id : reflection={output.claim_id} vs store={store.claim_id}.",
                source_ref=store.claim_id,
            )
        valid_ids = {ev.evidence_id for ev in store.evidences}
        for critique in output.critiques:
            for eid in critique.evidence_ids:
                if eid not in valid_ids:
                    logger.warning(
                        "[citation_invalid] Identifiant inexistant dans ReflectionCritique (%s) : %s",
                        store.claim_id,
                        eid,
                    )
                    raise AgentOutputValidationError(
                        "citation_invalid",
                        f"Identifiant de preuve inexistant dans ReflectionCritique : {eid}",
                        source_ref=store.claim_id,
                    )
        if output.corrected_output is not None:
            self.validate_generator_output(output.corrected_output, store=store)

    def build_final_result(
        self,
        *,
        context: AgentExecutionContext,
        generator_output: GeneratorOutput,
        reflection_output: ReflectionOutput,
        total_metrics: AgentExecutionMetrics,
    ) -> FinalAnalysisResult:
        """Assemble et valide déterministement le FinalAnalysisResult."""
        store_copy = context.evidence_store.model_copy(deep=True)
        self.validate_reflection_output(reflection_output, store=store_copy)

        if reflection_output.decision == "rejected":
            logger.warning(
                "Revue humaine requise suite au rejet par ReflectionAgent (%s) : %s",
                context.claim_id,
                reflection_output.justification,
            )
            fallback_store = EvidenceStore(
                claim_id=store_copy.claim_id,
                domain=store_copy.domain,
                evidences=[ev.model_copy(deep=True) for ev in store_copy.evidences],
                fraud=FraudAssessment(score=0.0, signals=[]),
                consistency=ConsistencyReport(
                    status="ambiguous",
                    issues=[reflection_output.justification],
                ),
            )
            fallback_analysis = ConsistencyAnalysisResult(
                claim_id=store_copy.claim_id,
                incident_category=generator_output.incident_category,
                relevance=[],
                findings=[],
                evidence_store=fallback_store,
                limitations=[
                    "Analyse initiale rejetée par le ReflectionAgent : revue humaine requise.",
                    *list(generator_output.limitations),
                ],
                tool_calls_used=list(context.tool_calls_used),
                analysis_mode="hybrid_agent",
                metrics=total_metrics,
            )
            return FinalAnalysisResult(
                claim_id=context.claim_id,
                analysis=fallback_analysis,
                generator_output=generator_output,
                reflection_output=reflection_output,
                reflection_decision="rejected",
                requires_human_review=True,
                validation_passed=False,
                validation_errors=[reflection_output.justification],
                total_metrics=total_metrics,
            )

        candidate = (
            reflection_output.corrected_output
            if reflection_output.decision == "corrected" and reflection_output.corrected_output is not None
            else generator_output
        )
        validated = self.validate_generator_output(
            candidate,
            store=store_copy,
            tool_calls_used=context.tool_calls_used,
        ).model_copy(update={"metrics": total_metrics})

        return FinalAnalysisResult(
            claim_id=context.claim_id,
            analysis=validated,
            generator_output=generator_output,
            reflection_output=reflection_output,
            reflection_decision=reflection_output.decision,
            requires_human_review=reflection_output.requires_human_review,
            validation_passed=True,
            validation_errors=[],
            total_metrics=total_metrics,
        )

