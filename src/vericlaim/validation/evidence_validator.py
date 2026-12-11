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
from vericlaim.validation.structural_checks import (
    validate_clean_candidate_structure,
    verify_correction_bijection,
)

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
        """Valide un GeneratorOutput via les contrôles structurels et les règles déterministes."""
        if output.claim_id != store.claim_id:
            raise AgentOutputValidationError(
                "invalid_input",
                f"Incohérence claim_id : generator={output.claim_id} vs store={store.claim_id}.",
                source_ref=store.claim_id,
            )
        validate_clean_candidate_structure(output, store)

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
            require_minimum_coverage=True,
        )

    def validate_reflection_output(
        self,
        output: ReflectionOutput,
        *,
        store: EvidenceStore,
        original_generator_output: GeneratorOutput | None = None,
    ) -> None:
        """Vérifie citations, identité du dossier, sortie corrigée et bijection des corrections."""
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
        for corr in output.corrections:
            if corr.target_type == "relevance_assessment" and corr.target_key not in valid_ids:
                logger.warning(
                    "[citation_invalid] target_key inexistant dans ReflectionCorrection (%s) : %s",
                    store.claim_id,
                    corr.target_key,
                )
                raise AgentOutputValidationError(
                    "citation_invalid",
                    f"target_key inexistant dans ReflectionCorrection : {corr.target_key}",
                    source_ref=store.claim_id,
                )
            for eid in corr.supporting_evidence_ids:
                if eid not in valid_ids:
                    logger.warning(
                        "[citation_invalid] Identifiant inexistant dans ReflectionCorrection (%s) : %s",
                        store.claim_id,
                        eid,
                    )
                    raise AgentOutputValidationError(
                        "citation_invalid",
                        f"Identifiant de preuve inexistant dans ReflectionCorrection : {eid}",
                        source_ref=store.claim_id,
                    )

        if output.corrected_output is not None:
            self.validate_generator_output(output.corrected_output, store=store)
            if original_generator_output is not None:
                verify_correction_bijection(
                    original=original_generator_output,
                    reflection=output,
                    store=store,
                )

    def build_final_result(
        self,
        *,
        context: AgentExecutionContext,
        generator_output: GeneratorOutput,
        reflection_output: ReflectionOutput,
        total_metrics: AgentExecutionMetrics,
    ) -> FinalAnalysisResult:
        """Assemble et valide déterministement le FinalAnalysisResult."""
        claim_ids = {
            context.claim_id,
            context.claim.claim_id,
            context.evidence_store.claim_id,
            generator_output.claim_id,
            reflection_output.claim_id,
        }
        if len(claim_ids) != 1:
            raise AgentOutputValidationError(
                "invalid_input",
                f"Incohérence de claim_id dans build_final_result : "
                f"context={context.claim_id}, claim={context.claim.claim_id}, "
                f"store={context.evidence_store.claim_id}, generator={generator_output.claim_id}, "
                f"reflection={reflection_output.claim_id}.",
                source_ref=context.claim_id,
            )

        store_copy = context.evidence_store.model_copy(deep=True)
        self.validate_reflection_output(
            reflection_output,
            store=store_copy,
            original_generator_output=generator_output,
        )

        if reflection_output.decision == "rejected":
            reason = reflection_output.rejection_reason or reflection_output.justification
            logger.warning(
                "Revue humaine requise suite au rejet par ReflectionAgent (%s) : %s",
                context.claim_id,
                reason,
            )
            combined_issues = list(store_copy.consistency.issues)
            if reason not in combined_issues:
                combined_issues.append(reason)

            fallback_store = EvidenceStore(
                claim_id=store_copy.claim_id,
                domain=store_copy.domain,
                evidences=[ev.model_copy(deep=True) for ev in store_copy.evidences],
                fraud=FraudAssessment(score=0.0, signals=[]),
                consistency=ConsistencyReport(
                    status="ambiguous",
                    issues=combined_issues,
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
                validation_errors=[reason],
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

        requires_human_review = reflection_output.requires_human_review or (
            validated.evidence_store.consistency.status == "ambiguous"
        )
        return FinalAnalysisResult(
            claim_id=context.claim_id,
            analysis=validated,
            generator_output=generator_output,
            reflection_output=reflection_output,
            reflection_decision=reflection_output.decision,
            requires_human_review=requires_human_review,
            validation_passed=True,
            validation_errors=[],
            total_metrics=total_metrics,
        )
