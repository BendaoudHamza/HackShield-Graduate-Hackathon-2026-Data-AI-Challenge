"""Full end-to-end ClaimsPipeline with M6 guarded opt-in Early Exit.

Supported ``early_exit_mode`` values:
- ``"disabled"``: M4 full pipeline without preliminary gate computation.
- ``"shadow"`` (default): Runs BasicClaimFacts, ManifestGate, Preliminary Coverage, and all 7
  early-exit guards, then ALWAYS executes the full M4 S4–S6 pipeline (``early_exit_used=False``).
- ``"enabled"`` (explicit opt-in): Skips S4–S5B ONLY when all 7 guards pass and DecisionRouter
  coherence succeeds, recording ``evidence_analysis_status="not_analyzed_early_exit"`` and
  preserving the preliminary decision basis. Falls back to full M4 analysis whenever any guard
  fails or is unknown.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vericlaim.analysis.llm import LLMBackend
from vericlaim.coverage import (
    CoverageAssessment,
    CoverageEngine,
    EvaluatedRequirement,
    evaluate_evidence_sufficiency,
)
from vericlaim.coverage.manifest_gate import (
    EarlyExitEvaluation,
    ManifestAssessment,
    evaluate_early_exit_guards,
    evaluate_manifest,
)
from vericlaim.decision import DecisionRouter, FinalDecision
from vericlaim.fraud import ClaimFraudAssessment, evaluate_fraud_l1, evaluate_fraud_l2
from vericlaim.ingestion import (
    build_claim_evidences,
    load_sample_claim,
    load_synthetic_claim,
)
from vericlaim.orchestration.basic_facts import BasicClaimFacts, extract_basic_claim_facts
from vericlaim.orchestration.llm_config import LLMRuntimeConfig, build_llm_backend
from vericlaim.orchestration.orchestrator import AgentOrchestrator
from vericlaim.orchestration.shadow_evaluation import (
    PathComparisonMetrics,
    ShadowAgentDiagnostic,
    ShadowEvidenceAgentConfig,
    build_pre_reasoning_store,
    compare_active_vs_shadow,
    run_shadow_evidence_agent,
)
from vericlaim.policy import PolicyPackage, PolicyService
from vericlaim.schemas.agent_contracts import FinalAnalysisResult
from vericlaim.schemas.claim import IngestionError, NormalizedClaim
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    EvidenceStore,
    FraudAssessment as LegacyStoreFraudAssessment,
    NonEmptyStr,
)
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, PDFAnalysisOutput

EarlyExitMode = Literal["disabled", "shadow", "enabled"]
DecisionBasis = Literal["validated_full_analysis", "preliminary_early_exit"]
_ALLOWED_EARLY_EXIT_MODES = frozenset({"disabled", "shadow", "enabled"})


def _ordered_unique(items: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _compute_artifact_hashes(
    claim: NormalizedClaim,
    explicit_hashes: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Compute SHA-256 digests of existing submitted attachments without mutating files."""
    if explicit_hashes is not None:
        return {str(k): str(v) for k, v in explicit_hashes.items()}
    hashes: dict[str, str] = {}
    for idx, att in enumerate(claim.attachments):
        if not att.exists or not att.resolved_path.is_file():
            continue
        try:
            digest = hashlib.sha256(att.resolved_path.read_bytes()).hexdigest()
        except OSError:
            continue
        key = f"{att.original_path}#{idx}" if att.original_path in hashes else att.original_path
        hashes[key] = digest
    return hashes


class ClaimPipelineResult(BaseModel):
    """Strict immutable audit bundle returned by ClaimsPipeline.run()."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    policy_package: PolicyPackage
    fraud_l1: ClaimFraudAssessment
    final_analysis: FinalAnalysisResult | None = None
    evidence_sufficiency: tuple[EvaluatedRequirement, ...] = ()
    coverage_assessment: CoverageAssessment
    fraud_assessment: ClaimFraudAssessment
    final_decision: FinalDecision
    evidence_store: EvidenceStore
    image_outputs: tuple[ImageAnalysisOutput, ...] = ()
    pdf_outputs: tuple[PDFAnalysisOutput, ...] = ()
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    early_exit_mode: EarlyExitMode = "shadow"
    basic_facts: BasicClaimFacts | None = None
    manifest_assessment: ManifestAssessment | None = None
    preliminary_coverage: CoverageAssessment | None = None
    early_exit_evaluation: EarlyExitEvaluation | None = None
    early_exit_used: bool = False
    decision_basis: DecisionBasis = "validated_full_analysis"
    shadow_evidence_diagnostic: ShadowAgentDiagnostic | None = None
    shadow_comparison: PathComparisonMetrics | None = None

    @model_validator(mode="after")
    def _validate_claim_id_alignment(self) -> "ClaimPipelineResult":
        ids = {
            self.claim_id,
            self.fraud_l1.claim_id,
            self.fraud_assessment.claim_id,
            self.final_decision.claim_id,
            self.evidence_store.claim_id,
        }
        if self.final_analysis is not None:
            ids.add(self.final_analysis.claim_id)
        if self.basic_facts is not None:
            ids.add(self.basic_facts.claim_id)
        if self.manifest_assessment is not None:
            ids.add(self.manifest_assessment.claim_id)
        if self.shadow_evidence_diagnostic is not None:
            ids.add(self.shadow_evidence_diagnostic.claim_id)
        if self.shadow_comparison is not None:
            ids.add(self.shadow_comparison.claim_id)
        if len(ids) != 1:
            raise ValueError(
                f"Inconsistent claim_id across ClaimPipelineResult components: {sorted(ids)}"
            )
        if self.preliminary_coverage is not None and self.preliminary_coverage.stage != "preliminary":
            raise ValueError(
                f"preliminary_coverage must have stage='preliminary', "
                f"got {self.preliminary_coverage.stage!r}."
            )

        if self.early_exit_used:
            if self.early_exit_mode != "enabled":
                raise ValueError(
                    f"early_exit_used=True is only permitted when early_exit_mode='enabled', "
                    f"got {self.early_exit_mode!r}."
                )
            if self.decision_basis != "preliminary_early_exit":
                raise ValueError(
                    "early_exit_used=True requires decision_basis='preliminary_early_exit'."
                )
            if self.final_analysis is not None:
                raise ValueError("early_exit_used=True requires final_analysis=None.")
            if self.image_outputs or self.pdf_outputs:
                raise ValueError(
                    "early_exit_used=True requires empty image_outputs and pdf_outputs."
                )
            if self.evidence_sufficiency:
                raise ValueError(
                    "early_exit_used=True requires empty post-extraction evidence_sufficiency."
                )
            if self.early_exit_evaluation is None or not self.early_exit_evaluation.early_exit_eligible:
                raise ValueError(
                    "early_exit_used=True requires early_exit_evaluation.early_exit_eligible=True."
                )
            if self.coverage_assessment.stage != "preliminary":
                raise ValueError(
                    "early_exit_used=True must preserve preliminary CoverageAssessment "
                    f"(stage='preliminary'), got {self.coverage_assessment.stage!r}."
                )
            if self.coverage_assessment.fact_basis != "declared":
                raise ValueError(
                    "early_exit_used=True must preserve fact_basis='declared', "
                    f"got {self.coverage_assessment.fact_basis!r}."
                )
            if self.fraud_assessment.level != "basic":
                raise ValueError(
                    "early_exit_used=True must preserve Fraud L1 level='basic', "
                    f"got {self.fraud_assessment.level!r}."
                )
            if self.final_decision.evidence_analysis_status != "not_analyzed_early_exit":
                raise ValueError(
                    "early_exit_used=True requires "
                    "final_decision.evidence_analysis_status='not_analyzed_early_exit'."
                )
            if self.final_decision.fraud_assessment_level != "basic":
                raise ValueError(
                    "early_exit_used=True requires final_decision.fraud_assessment_level='basic'."
                )
        else:
            if self.decision_basis != "validated_full_analysis":
                raise ValueError(
                    "early_exit_used=False requires decision_basis='validated_full_analysis'."
                )
            if self.final_analysis is None:
                raise ValueError("early_exit_used=False requires a non-None final_analysis.")
            if self.coverage_assessment.stage != "final":
                raise ValueError(
                    f"coverage_assessment must have stage='final', "
                    f"got {self.coverage_assessment.stage!r}."
                )
            if self.fraud_assessment.level != "full":
                raise ValueError(
                    f"fraud_assessment must have level='full' after full analysis, "
                    f"got {self.fraud_assessment.level!r}."
                )
            if self.final_decision.evidence_analysis_status == "not_analyzed_early_exit":
                raise ValueError(
                    "early_exit_used=False must not report evidence_analysis_status='not_analyzed_early_exit'."
                )
        return self

    def to_evaluator_dict(self) -> dict[str, Any]:
        """Serialize the final decision into the evaluator-compatible dictionary format."""
        return self.final_decision.to_evaluator_dict()


class ClaimsPipeline:
    """Thin deterministic coordinator executing the VeriClaim workflow with guarded opt-in Early Exit.

    - ``early_exit_mode="shadow"`` (default): executes BasicClaimFacts, PolicyService, Fraud L1,
      ManifestGate, Preliminary Coverage, and all 7 Early-Exit Guards, then ALWAYS executes the
      full M4 evidence pipeline, final coverage, Fraud L2, and DecisionRouter.
    - ``early_exit_mode="disabled"``: skips the preliminary gate and runs the M4 workflow directly.
    - ``early_exit_mode="enabled"`` (explicit opt-in): skips S4–S5B only when all 7 guards pass
      and DecisionRouter coherence succeeds; otherwise falls back to the full M4 workflow.
    """

    def __init__(
        self,
        *,
        policy_service: PolicyService | None = None,
        orchestrator: AgentOrchestrator | None = None,
        coverage_engine: CoverageEngine | None = None,
        decision_router: DecisionRouter | None = None,
        early_exit_mode: EarlyExitMode = "shadow",
        llm_config: LLMRuntimeConfig | None = None,
        llm_backend: LLMBackend | None = None,
        shadow_evidence_agent_config: ShadowEvidenceAgentConfig | None = None,
        shadow_llm_backend: LLMBackend | None = None,
    ) -> None:
        if early_exit_mode not in _ALLOWED_EARLY_EXIT_MODES:
            raise ValueError(
                f"Unsupported early_exit_mode={early_exit_mode!r}. "
                "Supported modes are 'disabled', 'shadow', or 'enabled'."
            )
        if orchestrator is not None and (
            llm_backend is not None
            or (llm_config is not None and llm_config.mode == "live")
        ):
            raise ValueError(
                "Pass either an explicit orchestrator OR llm_config/llm_backend, not both, "
                "to avoid silently ignoring LLM configuration."
            )
        if llm_backend is not None and llm_config is not None and llm_config.mode == "deterministic":
            raise ValueError(
                "Contradictory LLM configuration: llm_backend cannot be combined with "
                "llm_config.mode='deterministic'."
            )

        resolved_llm_config = llm_config or (
            orchestrator.llm_config if orchestrator is not None else LLMRuntimeConfig.deterministic()
        )
        resolved_backend = (
            orchestrator.llm_backend
            if orchestrator is not None
            else (llm_backend if llm_backend is not None else build_llm_backend(resolved_llm_config))
        )

        self._policy_service = policy_service or PolicyService()
        self._orchestrator = orchestrator or AgentOrchestrator(
            llm_backend=resolved_backend,
            llm_config=resolved_llm_config if resolved_llm_config.mode == "live" else None,
        )
        self._coverage_engine = coverage_engine or CoverageEngine()
        self._decision_router = decision_router or DecisionRouter()
        self._early_exit_mode: EarlyExitMode = early_exit_mode
        self._llm_config = resolved_llm_config
        self._llm_backend = resolved_backend
        self._shadow_evidence_agent_config = (
            shadow_evidence_agent_config or ShadowEvidenceAgentConfig(enabled=False)
        )
        self._shadow_llm_backend = shadow_llm_backend

    @classmethod
    def from_env(
        cls,
        env_path: Path | str = ".env",
        *,
        early_exit_mode: EarlyExitMode = "shadow",
        timeout_seconds: float = 30.0,
        max_rate_limit_retries: int = 2,
        generator_validation_retries: int = 1,
        reflection_validation_retries: int = 1,
        shadow_evidence_agent_config: ShadowEvidenceAgentConfig | None = None,
        policy_service: PolicyService | None = None,
        coverage_engine: CoverageEngine | None = None,
        decision_router: DecisionRouter | None = None,
    ) -> "ClaimsPipeline":
        """Explicit opt-in factory constructing a live LLM-backed ``ClaimsPipeline`` from env/.env.

        Fails eagerly with ``LLMProviderError`` if ``LLM_API_KEY`` or ``LLM_MODEL`` is missing.
        """
        cfg = LLMRuntimeConfig.from_env(
            env_path,
            mode="live",
            timeout_seconds=timeout_seconds,
            max_rate_limit_retries=max_rate_limit_retries,
            generator_validation_retries=generator_validation_retries,
            reflection_validation_retries=reflection_validation_retries,
        )
        return cls(
            policy_service=policy_service,
            coverage_engine=coverage_engine,
            decision_router=decision_router,
            early_exit_mode=early_exit_mode,
            llm_config=cfg,
            shadow_evidence_agent_config=shadow_evidence_agent_config,
        )

    @property
    def llm_config(self) -> LLMRuntimeConfig:
        return self._llm_config

    @property
    def llm_backend(self) -> LLMBackend | None:
        return self._llm_backend

    @property
    def shadow_evidence_agent_config(self) -> ShadowEvidenceAgentConfig:
        return self._shadow_evidence_agent_config

    @property
    def policy_service(self) -> PolicyService:
        return self._policy_service

    @property
    def orchestrator(self) -> AgentOrchestrator:
        return self._orchestrator

    @property
    def coverage_engine(self) -> CoverageEngine:
        return self._coverage_engine

    @property
    def decision_router(self) -> DecisionRouter:
        return self._decision_router

    @property
    def early_exit_mode(self) -> EarlyExitMode:
        return self._early_exit_mode

    def run(
        self,
        claim: NormalizedClaim,
        *,
        task_instructions: str = "",
        artifact_hashes: Mapping[str, str] | None = None,
        allow_inline_policy_fallback: bool | None = None,
        early_exit_mode: EarlyExitMode | None = None,
    ) -> ClaimPipelineResult:
        """Execute the full claim-processing pipeline on a validated ``NormalizedClaim``."""
        mode = self._early_exit_mode if early_exit_mode is None else early_exit_mode
        if mode not in _ALLOWED_EARLY_EXIT_MODES:
            raise ValueError(
                f"Unsupported early_exit_mode={mode!r}. "
                "Supported modes are 'disabled', 'shadow', or 'enabled'."
            )

        # Step 1: Claim intake validation, attachment fingerprinting, and base EvidenceStore
        if not isinstance(claim, NormalizedClaim):
            raise IngestionError("invalid_input", "A valid NormalizedClaim is required.")

        claim_copy = claim.model_copy(deep=True)
        computed_hashes = _compute_artifact_hashes(claim_copy, artifact_hashes)
        base_store = EvidenceStore(
            claim_id=claim_copy.claim_id,
            domain=claim_copy.domain,
            evidences=build_claim_evidences(claim_copy),
            fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
            consistency=ConsistencyReport(status="consistent", issues=[]),
        )

        # Step 2 (shadow/enabled): Extract BasicClaimFacts projection over claim + base EvidenceStore
        basic_facts: BasicClaimFacts | None = None
        if mode in ("shadow", "enabled"):
            basic_facts = extract_basic_claim_facts(claim_copy, base_store)

        # Step 3: Policy resolution (S2A)
        use_inline = (
            allow_inline_policy_fallback
            if allow_inline_policy_fallback is not None
            else (claim_copy.source_format == "sample_claim")
        )
        policy_package = self._policy_service.resolve(
            claim_copy.policy.policy_id,
            claim_copy.incident.incident_date,
            inline_policy=claim_copy.policy if use_inline else None,
        )

        # Step 4: Fraud Level 1 basic screening (S2B)
        fraud_l1 = evaluate_fraud_l1(
            claim_copy,
            policy_package=policy_package,
            evidence_store=base_store,
            artifact_hashes=computed_hashes,
        )

        # Steps 5–7 (shadow/enabled): ManifestGate, Preliminary Coverage, and 7 Early-Exit Guards
        manifest_assessment: ManifestAssessment | None = None
        preliminary_coverage: CoverageAssessment | None = None
        early_exit_evaluation: EarlyExitEvaluation | None = None
        if mode in ("shadow", "enabled"):
            assert basic_facts is not None
            manifest_assessment = evaluate_manifest(policy_package, claim_copy, basic_facts)
            preliminary_coverage = self._coverage_engine.evaluate_preliminary(
                policy_package,
                basic_facts,
                fraud_l1,
                manifest_assessment,
                evidence_store=base_store,
            )
            early_exit_evaluation = evaluate_early_exit_guards(
                policy_package,
                basic_facts,
                preliminary_coverage,
                fraud_l1,
                manifest_assessment,
                claim=claim_copy,
                evidence_store=base_store,
            )

        # Guarded opt-in Early Exit (ONLY when mode="enabled" AND all 7 guards pass)
        if (
            mode == "enabled"
            and basic_facts is not None
            and preliminary_coverage is not None
            and early_exit_evaluation is not None
            and early_exit_evaluation.early_exit_eligible
        ):
            supporting_fact_ids = tuple(
                f.fact_id
                for f in (
                    basic_facts.policy_id,
                    basic_facts.incident_date,
                    basic_facts.incident_description,
                    basic_facts.declared_incident_category,
                    basic_facts.declared_mechanical_failure,
                    basic_facts.declared_collision_involvement,
                )
            )
            passed_guard_ids = tuple(g.guard_id for g in early_exit_evaluation.guards)
            early_exit_coverage = preliminary_coverage.model_copy(
                update={
                    "reason_codes": _ordered_unique(
                        [
                            *preliminary_coverage.reason_codes,
                            "early_exit_preliminary_basis",
                            "evidence_not_analyzed_early_exit",
                        ]
                    ),
                    "limitations": _ordered_unique(
                        [
                            *preliminary_coverage.limitations,
                            (
                                "Early exit executed on preliminary declared-fact basis "
                                "(stage='preliminary', fact_basis='declared'); full multimodal "
                                "evidence analysis and Fraud L2 were not performed."
                            ),
                            f"Supporting BasicClaimFacts fact_ids: {', '.join(supporting_fact_ids)}.",
                            f"Early-exit guards passed (7/7): {', '.join(passed_guard_ids)}.",
                            (
                                "Fraud assessment reflects Fraud L1 basic screening only "
                                "(level='basic'); not equivalent to full Fraud L2 analysis."
                            ),
                        ]
                    ),
                }
            )
            early_decision = self._decision_router.assemble_and_route(
                claim_id=claim_copy.claim_id,
                policy_package=policy_package,
                coverage_assessment=early_exit_coverage,
                fraud_assessment=fraud_l1,
                evidence_store=base_store,
                final_analysis=None,
                evidence_analysis_status="not_analyzed_early_exit",
            )
            # Fail closed: accept early exit only if DecisionRouter coherence and automatic routing succeed.
            if (
                early_decision.coherence_passed
                and early_decision.final_route == "automatic"
                and early_decision.coverage_decision == "not_covered"
                and early_decision.fraud_risk == "low"
            ):
                shadow_diag_ee = (
                    ShadowAgentDiagnostic(
                        claim_id=claim_copy.claim_id,
                        enabled=True,
                        executed=False,
                        status="skipped_early_exit",
                    )
                    if self._shadow_evidence_agent_config.enabled
                    else None
                )
                return ClaimPipelineResult(
                    claim_id=claim_copy.claim_id,
                    policy_package=policy_package,
                    fraud_l1=fraud_l1,
                    final_analysis=None,
                    evidence_sufficiency=(),
                    coverage_assessment=early_exit_coverage,
                    fraud_assessment=fraud_l1,
                    final_decision=early_decision,
                    evidence_store=base_store,
                    image_outputs=(),
                    pdf_outputs=(),
                    artifact_hashes=computed_hashes,
                    early_exit_mode=mode,
                    basic_facts=basic_facts,
                    manifest_assessment=manifest_assessment,
                    preliminary_coverage=preliminary_coverage,
                    early_exit_evaluation=early_exit_evaluation,
                    early_exit_used=True,
                    decision_basis="preliminary_early_exit",
                    shadow_evidence_diagnostic=shadow_diag_ee,
                    shadow_comparison=None,
                )

        # Step 8: Full evidence analysis via existing AgentOrchestrator (S4)
        final_analysis, image_outputs, pdf_outputs = (
            self._orchestrator.run_multimodal_with_diagnostics(
                claim_copy,
                task_instructions=task_instructions,
            )
        )
        evidence_store = final_analysis.analysis.evidence_store
        analysis = final_analysis.analysis

        # Step 9: Policy-aware evidence sufficiency (separate from EvidenceValidator)
        evidence_sufficiency = evaluate_evidence_sufficiency(
            policy_package,
            evidence_store,
            analysis,
            image_outputs=image_outputs,
            pdf_outputs=pdf_outputs,
        )

        # Step 10: Final deterministic coverage evaluation (S5A — never overwritten by preliminary)
        coverage_assessment = self._coverage_engine.evaluate(
            policy_package,
            evidence_store,
            analysis,
            stage="final",
            fact_basis="validated",
            final_analysis=final_analysis,
            image_outputs=image_outputs,
            pdf_outputs=pdf_outputs,
        )

        # Step 11: Fraud Level 2 full assessment (S5B — strictly independent of CoverageAssessment)
        fraud_assessment = evaluate_fraud_l2(
            evidence_store,
            analysis,
            final_analysis=final_analysis,
            evaluated_requirements=evidence_sufficiency,
            l1_assessment=fraud_l1,
            policy_package=policy_package,
            pdf_outputs=pdf_outputs,
            image_outputs=image_outputs,
        )

        # Step 12: Final decision assembly, provenance/coherence checks, and routing (S6)
        final_decision = self._decision_router.assemble_and_route(
            claim_id=claim_copy.claim_id,
            policy_package=policy_package,
            coverage_assessment=coverage_assessment,
            fraud_assessment=fraud_assessment,
            evidence_store=evidence_store,
            final_analysis=final_analysis,
        )

        # Optional isolated shadow EvidenceAnalysisAgent diagnostic (disabled by default).
        # Runs strictly AFTER all active coverage/fraud/routing decisions are finalized so it
        # can NEVER mutate EvidenceStore or influence any business decision.
        shadow_diag: ShadowAgentDiagnostic | None = None
        shadow_comp: PathComparisonMetrics | None = None
        if self._shadow_evidence_agent_config.enabled:
            pre_reasoning_store = build_pre_reasoning_store(
                claim_copy,
                image_outputs=image_outputs,
                pdf_outputs=pdf_outputs,
            )
            effective_shadow_backend = (
                self._shadow_llm_backend
                if self._shadow_llm_backend is not None
                else self._llm_backend
            )
            shadow_diag = run_shadow_evidence_agent(
                claim_copy,
                pre_reasoning_store,
                config=self._shadow_evidence_agent_config,
                backend=effective_shadow_backend,
            )
            shadow_comp = compare_active_vs_shadow(
                final_analysis,
                evidence_store,
                shadow_diag,
            )

        return ClaimPipelineResult(
            claim_id=claim_copy.claim_id,
            policy_package=policy_package,
            fraud_l1=fraud_l1,
            final_analysis=final_analysis,
            evidence_sufficiency=evidence_sufficiency,
            coverage_assessment=coverage_assessment,
            fraud_assessment=fraud_assessment,
            final_decision=final_decision,
            evidence_store=evidence_store,
            image_outputs=image_outputs,
            pdf_outputs=pdf_outputs,
            artifact_hashes=computed_hashes,
            early_exit_mode=mode,
            basic_facts=basic_facts,
            manifest_assessment=manifest_assessment,
            preliminary_coverage=preliminary_coverage,
            early_exit_evaluation=early_exit_evaluation,
            early_exit_used=False,
            decision_basis="validated_full_analysis",
            shadow_evidence_diagnostic=shadow_diag,
            shadow_comparison=shadow_comp,
        )

    def run_from_sample_claim(
        self,
        claim_path: Path | str,
        *,
        allowed_root: Path | None = None,
        strict_attachments: bool = False,
        task_instructions: str = "",
        early_exit_mode: EarlyExitMode | None = None,
    ) -> ClaimPipelineResult:
        """Load a sample-format claim via the existing loader and run the pipeline."""
        claim = load_sample_claim(
            claim_path,
            allowed_root=allowed_root,
            strict_attachments=strict_attachments,
        )
        return self.run(
            claim,
            task_instructions=task_instructions,
            early_exit_mode=early_exit_mode,
        )

    def run_from_synthetic_claim(
        self,
        claim_id: str,
        claims_path: Path | str,
        policies_path: Path | str,
        *,
        allowed_root: Path | None = None,
        strict_attachments: bool = False,
        task_instructions: str = "",
        early_exit_mode: EarlyExitMode | None = None,
    ) -> ClaimPipelineResult:
        """Load a synthetic-dataset claim via the existing loader and run the pipeline."""
        claim = load_synthetic_claim(
            claim_id,
            claims_path,
            policies_path,
            allowed_root=allowed_root,
            strict_attachments=strict_attachments,
        )
        return self.run(
            claim,
            task_instructions=task_instructions,
            early_exit_mode=early_exit_mode,
        )
