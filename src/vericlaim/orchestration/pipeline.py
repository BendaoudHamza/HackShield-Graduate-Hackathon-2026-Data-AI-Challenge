"""Full end-to-end ClaimsPipeline with M5 shadow-mode preliminary gate.

Milestone 5 adds BasicClaimFacts, ManifestGate, Preliminary Coverage, and Early-Exit Guard
evaluation in shadow mode (``early_exit_mode="disabled" | "shadow"``). Every claim ALWAYS
executes the complete M4 evidence analysis, final coverage, Fraud L2, and DecisionRouter path.
Early exit is NEVER performed in Milestone 5 (``early_exit_used`` is always ``False``).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
from vericlaim.orchestration.orchestrator import AgentOrchestrator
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

EarlyExitMode = Literal["disabled", "shadow"]
_ALLOWED_EARLY_EXIT_MODES = frozenset({"disabled", "shadow"})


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
    final_analysis: FinalAnalysisResult
    evidence_sufficiency: tuple[EvaluatedRequirement, ...]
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
    early_exit_used: Literal[False] = False

    @model_validator(mode="after")
    def _validate_claim_id_alignment(self) -> "ClaimPipelineResult":
        ids = {
            self.claim_id,
            self.fraud_l1.claim_id,
            self.final_analysis.claim_id,
            self.fraud_assessment.claim_id,
            self.final_decision.claim_id,
            self.evidence_store.claim_id,
        }
        if self.basic_facts is not None:
            ids.add(self.basic_facts.claim_id)
        if self.manifest_assessment is not None:
            ids.add(self.manifest_assessment.claim_id)
        if len(ids) != 1:
            raise ValueError(
                f"Inconsistent claim_id across ClaimPipelineResult components: {sorted(ids)}"
            )
        if self.preliminary_coverage is not None and self.preliminary_coverage.stage != "preliminary":
            raise ValueError(
                f"preliminary_coverage must have stage='preliminary', "
                f"got {self.preliminary_coverage.stage!r}."
            )
        if self.coverage_assessment.stage != "final":
            raise ValueError(
                f"coverage_assessment must have stage='final', "
                f"got {self.coverage_assessment.stage!r}."
            )
        return self

    def to_evaluator_dict(self) -> dict[str, Any]:
        """Serialize the final decision into the evaluator-compatible dictionary format."""
        return self.final_decision.to_evaluator_dict()


class ClaimsPipeline:
    """Thin deterministic coordinator executing the VeriClaim workflow with shadow-mode S3 gate.

    In ``early_exit_mode="shadow"`` (default), executes BasicClaimFacts, PolicyService, Fraud L1,
    ManifestGate, Preliminary Coverage, and Early-Exit Guard evaluation, then ALWAYS executes the
    full M4 evidence pipeline, final coverage, Fraud L2, and DecisionRouter.
    In ``early_exit_mode="disabled"``, skips the preliminary gate and runs the M4 workflow directly.
    """

    def __init__(
        self,
        *,
        policy_service: PolicyService | None = None,
        orchestrator: AgentOrchestrator | None = None,
        coverage_engine: CoverageEngine | None = None,
        decision_router: DecisionRouter | None = None,
        early_exit_mode: EarlyExitMode = "shadow",
    ) -> None:
        if early_exit_mode not in _ALLOWED_EARLY_EXIT_MODES:
            raise ValueError(
                f"Unsupported early_exit_mode={early_exit_mode!r}. "
                "Milestone 5 supports only 'disabled' or 'shadow' (no automatic early exit)."
            )
        self._policy_service = policy_service or PolicyService()
        self._orchestrator = orchestrator or AgentOrchestrator()
        self._coverage_engine = coverage_engine or CoverageEngine()
        self._decision_router = decision_router or DecisionRouter()
        self._early_exit_mode: EarlyExitMode = early_exit_mode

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
                "Milestone 5 supports only 'disabled' or 'shadow' (no automatic early exit)."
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

        # Step 2 (shadow): Extract BasicClaimFacts projection over claim + base EvidenceStore
        basic_facts: BasicClaimFacts | None = None
        if mode == "shadow":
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

        # Steps 5–7 (shadow): ManifestGate, Preliminary Coverage, Early-Exit Guards (NO skip!)
        manifest_assessment: ManifestAssessment | None = None
        preliminary_coverage: CoverageAssessment | None = None
        early_exit_evaluation: EarlyExitEvaluation | None = None
        if mode == "shadow":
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
            )

        # Step 8: ALWAYS execute full evidence analysis via existing AgentOrchestrator (S4)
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
        )

    def run_from_sample_claim(
        self,
        claim_path: Path | str,
        *,
        allowed_root: Path | None = None,
        strict_attachments: bool = False,
        task_instructions: str = "",
    ) -> ClaimPipelineResult:
        """Load a sample-format claim via the existing loader and run the full pipeline."""
        claim = load_sample_claim(
            claim_path,
            allowed_root=allowed_root,
            strict_attachments=strict_attachments,
        )
        return self.run(claim, task_instructions=task_instructions)

    def run_from_synthetic_claim(
        self,
        claim_id: str,
        claims_path: Path | str,
        policies_path: Path | str,
        *,
        allowed_root: Path | None = None,
        strict_attachments: bool = False,
        task_instructions: str = "",
    ) -> ClaimPipelineResult:
        """Load a synthetic-dataset claim via the existing loader and run the full pipeline."""
        claim = load_synthetic_claim(
            claim_id,
            claims_path,
            policies_path,
            allowed_root=allowed_root,
            strict_attachments=strict_attachments,
        )
        return self.run(claim, task_instructions=task_instructions)
