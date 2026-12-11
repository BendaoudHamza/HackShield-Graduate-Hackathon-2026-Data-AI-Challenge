"""Full end-to-end ClaimsPipeline coordinating Policy, Fraud, Evidence, Coverage, and Routing (M4).

Milestone 4 executes the full analysis path for every claim without Early Exit.
Early Exit, BasicClaimFacts, Preliminary Coverage, and ManifestGate are deferred to M5/M6.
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
from vericlaim.decision import DecisionRouter, FinalDecision
from vericlaim.fraud import ClaimFraudAssessment, evaluate_fraud_l1, evaluate_fraud_l2
from vericlaim.ingestion import (
    build_claim_evidences,
    load_sample_claim,
    load_synthetic_claim,
)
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
    """Strict immutable audit bundle returned by ClaimsPipeline.run() (Milestone 4)."""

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
        if len(ids) != 1:
            raise ValueError(
                f"Inconsistent claim_id across ClaimPipelineResult components: {sorted(ids)}"
            )
        return self

    def to_evaluator_dict(self) -> dict[str, Any]:
        """Serialize the final decision into the evaluator-compatible dictionary format."""
        return self.final_decision.to_evaluator_dict()


class ClaimsPipeline:
    """Thin deterministic coordinator executing the full VeriClaim decision workflow (M4).

    Execution sequence (no Early Exit):
    1. Claim intake validation & attachment SHA-256 fingerprinting.
    2. Policy resolution via ``PolicyService``.
    3. Fraud Level 1 basic screening via ``evaluate_fraud_l1``.
    4. Full multimodal & multi-agent evidence analysis via ``AgentOrchestrator``.
    5. Policy-aware evidence sufficiency via ``evaluate_evidence_sufficiency``.
    6. Final three-valued coverage evaluation via ``CoverageEngine(stage="final")``.
    7. Fraud Level 2 full assessment via ``evaluate_fraud_l2`` (independent of coverage).
    8. Provenance/coherence verification and routing via ``DecisionRouter``.
    """

    def __init__(
        self,
        *,
        policy_service: PolicyService | None = None,
        orchestrator: AgentOrchestrator | None = None,
        coverage_engine: CoverageEngine | None = None,
        decision_router: DecisionRouter | None = None,
    ) -> None:
        self._policy_service = policy_service or PolicyService()
        self._orchestrator = orchestrator or AgentOrchestrator()
        self._coverage_engine = coverage_engine or CoverageEngine()
        self._decision_router = decision_router or DecisionRouter()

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

    def run(
        self,
        claim: NormalizedClaim,
        *,
        task_instructions: str = "",
        artifact_hashes: Mapping[str, str] | None = None,
        allow_inline_policy_fallback: bool | None = None,
    ) -> ClaimPipelineResult:
        """Execute the full claim-processing pipeline on a validated ``NormalizedClaim``."""
        # Step 1: Claim intake validation & attachment fingerprinting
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

        # Step 2: Policy resolution (S2A)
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

        # Step 3: Fraud Level 1 basic screening (S2B)
        fraud_l1 = evaluate_fraud_l1(
            claim_copy,
            policy_package=policy_package,
            evidence_store=base_store,
            artifact_hashes=computed_hashes,
        )

        # Step 4: Full evidence analysis via existing AgentOrchestrator (S4 — always executed in M4)
        final_analysis, image_outputs, pdf_outputs = (
            self._orchestrator.run_multimodal_with_diagnostics(
                claim_copy,
                task_instructions=task_instructions,
            )
        )
        evidence_store = final_analysis.analysis.evidence_store
        analysis = final_analysis.analysis

        # Step 5: Policy-aware evidence sufficiency (separate from EvidenceValidator)
        evidence_sufficiency = evaluate_evidence_sufficiency(
            policy_package,
            evidence_store,
            analysis,
            image_outputs=image_outputs,
            pdf_outputs=pdf_outputs,
        )

        # Step 6: Final deterministic coverage evaluation (S5A)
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

        # Step 7: Fraud Level 2 full assessment (S5B — strictly independent of CoverageAssessment)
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

        # Step 8: Final decision assembly, provenance/coherence checks, and routing (S6)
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
