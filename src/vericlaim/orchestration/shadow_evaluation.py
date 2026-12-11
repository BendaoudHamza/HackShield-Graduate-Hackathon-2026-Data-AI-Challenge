"""Isolated shadow runner & comparison metrics for legacy EvidenceAnalysisAgent (Yassir-owned).

Strict isolation invariants:
- Disabled by default (``ShadowEvidenceAgentConfig(enabled=False)``).
- Operates on deep copies of ``NormalizedClaim`` and the pre-reasoning ``EvidenceStore``.
- Never mutates ``EvidenceStore`` and never overrides ``GeneratorAgent`` or ``ReflectionAgent``.
- Never affects ``CoverageEngine``, ``FraudAssessment``, ``DecisionRouter``, or Early Exit guards.
- Any failure is caught, sanitized (secret-redacted), and recorded in ``ShadowAgentDiagnostic``
  without failing the active pipeline.
"""

from __future__ import annotations

import re
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.adapters import EvidenceAdapter
from vericlaim.analysis.agent import EvidenceAnalysisAgent
from vericlaim.analysis.llm import LLMBackend
from vericlaim.ingestion import build_claim_evidences
from vericlaim.schemas.agent_contracts import FinalAnalysisResult
from vericlaim.schemas.analysis import ConsistencyAnalysisResult
from vericlaim.schemas.claim import NormalizedClaim
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    EvidenceStore,
    FraudAssessment as LegacyStoreFraudAssessment,
    NonEmptyStr,
)
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, PDFAnalysisOutput

ShadowExecutionStatus = Literal["disabled", "skipped_early_exit", "succeeded", "failed"]

_SECRET_REDACT_RE = re.compile(
    r"\b(?:(?:org|gsk|sk)[_-][A-Za-z0-9_-]+|AIza[A-Za-z0-9_-]+)\b"
)


def _sanitize_error_text(text: str) -> str:
    return _SECRET_REDACT_RE.sub("[REDACTED]", text)


class ShadowEvidenceAgentConfig(BaseModel):
    """Explicit opt-in configuration for running legacy EvidenceAnalysisAgent in shadow mode."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    max_tool_rounds: int = Field(default=5, ge=1, le=10)
    max_validation_retries: int = Field(default=0, ge=0, le=3)
    max_tool_workers: int = Field(default=4, ge=1, le=8)
    precompute_independent_tools: bool = False


class ShadowAgentDiagnostic(BaseModel):
    """Immutable diagnostic record capturing isolated shadow EvidenceAnalysisAgent execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    enabled: bool
    executed: bool
    status: ShadowExecutionStatus
    analysis: ConsistencyAnalysisResult | None = None
    error_type: str | None = None
    error_message: str | None = None
    llm_calls: int = Field(default=0, ge=0)
    tool_calls_total: int = Field(default=0, ge=0)
    tool_calls_used: tuple[str, ...] = ()
    latency_ms: float = Field(default=0.0, ge=0.0)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    invalid_evidence_ids: tuple[str, ...] = ()


class PathComparisonMetrics(BaseModel):
    """Objective comparison between Active Path (Generator+Reflection+Validator) and Shadow Agent."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: NonEmptyStr
    shadow_status: ShadowExecutionStatus
    active_incident_category: str
    shadow_incident_category: str | None = None
    incident_category_match: bool | None = None
    active_relevance_count: int = Field(ge=0)
    shadow_relevance_count: int = Field(default=0, ge=0)
    relevance_agreement_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    relevance_differences: dict[str, tuple[str, str]] = Field(default_factory=dict)
    active_contradiction_checks: tuple[str, ...] = ()
    shadow_contradiction_checks: tuple[str, ...] = ()
    contradiction_agreement: bool | None = None
    active_valid_citations_only: bool
    shadow_valid_citations_only: bool | None = None
    shadow_invalid_evidence_ids: tuple[str, ...] = ()
    active_store_coverage_ratio: float = Field(ge=0.0, le=1.0)
    shadow_store_coverage_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    active_llm_calls: int = Field(default=0, ge=0)
    shadow_llm_calls: int = Field(default=0, ge=0)
    active_tool_calls: int = Field(default=0, ge=0)
    shadow_tool_calls: int = Field(default=0, ge=0)
    active_latency_ms: float = Field(default=0.0, ge=0.0)
    shadow_latency_ms: float = Field(default=0.0, ge=0.0)
    shadow_error_message: str | None = None
    grounding_summary: NonEmptyStr


def build_pre_reasoning_store(
    claim: NormalizedClaim,
    *,
    image_outputs: tuple[ImageAnalysisOutput, ...],
    pdf_outputs: tuple[PDFAnalysisOutput, ...],
) -> EvidenceStore:
    """Reconstruct an isolated pre-reasoning EvidenceStore identical to S4 multimodal input.

    Ensures the shadow EvidenceAnalysisAgent sees the exact same form/policy/image/PDF
    evidences and ingestion issues without any leakage from GeneratorAgent or ReflectionAgent.
    """
    base_issues: list[str] = []
    if not claim.repair_estimate_attachments:
        base_issues.append("No repair estimate attachment provided.")
    for att in claim.missing_attachments:
        if att.attachment_type != "pdf":
            base_issues.append(f"Missing referenced attachment: {att.original_path}")

    base_store = EvidenceStore(
        claim_id=claim.claim_id,
        domain=claim.domain,
        evidences=build_claim_evidences(claim),
        fraud=LegacyStoreFraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(
            status="ambiguous" if base_issues else "consistent",
            issues=base_issues,
        ),
    )
    return EvidenceAdapter().merge_into_store(
        base_store,
        image_outputs=list(image_outputs),
        pdf_outputs=list(pdf_outputs),
    )


def _find_invalid_evidence_ids(
    analysis: ConsistencyAnalysisResult,
    valid_ids: set[str],
) -> tuple[str, ...]:
    invalid: list[str] = []
    for rel in analysis.relevance:
        if rel.evidence_id not in valid_ids:
            invalid.append(rel.evidence_id)
    for finding in analysis.findings:
        for eid in finding.evidence_ids:
            if eid not in valid_ids:
                invalid.append(eid)
        for eid in finding.excluded_evidence_ids:
            if eid not in valid_ids:
                invalid.append(eid)
    return tuple(dict.fromkeys(invalid))


def run_shadow_evidence_agent(
    claim: NormalizedClaim,
    pre_reasoning_store: EvidenceStore,
    *,
    config: ShadowEvidenceAgentConfig,
    backend: LLMBackend | None = None,
) -> ShadowAgentDiagnostic:
    """Execute legacy EvidenceAnalysisAgent in strict diagnostic shadow isolation.

    Never mutates ``claim`` or ``pre_reasoning_store`` and catches all failures explicitly.
    """
    if not config.enabled:
        return ShadowAgentDiagnostic(
            claim_id=claim.claim_id,
            enabled=False,
            executed=False,
            status="disabled",
        )

    claim_copy = claim.model_copy(deep=True)
    store_copy = pre_reasoning_store.model_copy(deep=True)
    valid_ids = {ev.evidence_id for ev in store_copy.evidences}

    t_start = time.perf_counter()
    try:
        agent = EvidenceAnalysisAgent(
            backend=backend,
            max_tool_rounds=config.max_tool_rounds,
            max_validation_retries=config.max_validation_retries,
            max_tool_workers=config.max_tool_workers,
            precompute_independent_tools=config.precompute_independent_tools,
        )
        result = agent.analyze(claim_copy, store_copy)
        elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
        metrics = result.metrics
        invalid_ids = _find_invalid_evidence_ids(result, valid_ids)
        return ShadowAgentDiagnostic(
            claim_id=claim.claim_id,
            enabled=True,
            executed=True,
            status="succeeded",
            analysis=result,
            llm_calls=metrics.llm_calls if metrics is not None else 0,
            tool_calls_total=(
                metrics.tool_calls_total if metrics is not None else len(result.tool_calls_used)
            ),
            tool_calls_used=tuple(result.tool_calls_used),
            latency_ms=metrics.latency_ms if metrics is not None else elapsed_ms,
            prompt_tokens=metrics.prompt_tokens if metrics is not None else None,
            completion_tokens=metrics.completion_tokens if metrics is not None else None,
            invalid_evidence_ids=invalid_ids,
        )
    except Exception as exc:  # noqa: BLE001 — shadow mode must isolate all failures
        elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
        return ShadowAgentDiagnostic(
            claim_id=claim.claim_id,
            enabled=True,
            executed=True,
            status="failed",
            error_type=type(exc).__name__,
            error_message=_sanitize_error_text(str(exc)) or type(exc).__name__,
            latency_ms=elapsed_ms,
        )


def compare_active_vs_shadow(
    final_analysis: FinalAnalysisResult,
    evidence_store: EvidenceStore,
    shadow_diagnostic: ShadowAgentDiagnostic,
) -> PathComparisonMetrics:
    """Compare Active Path vs Shadow EvidenceAnalysisAgent on grounded structural criteria."""
    active = final_analysis.analysis
    valid_ids = {ev.evidence_id for ev in evidence_store.evidences}
    total_store_eids = len(valid_ids)

    active_rel = {r.evidence_id: r.status for r in active.relevance}
    active_invalid = _find_invalid_evidence_ids(active, valid_ids)
    active_contradictions = tuple(
        sorted(f.check for f in active.findings if f.outcome == "inconsistent")
    )
    active_coverage = (
        round(len(set(active_rel) & valid_ids) / total_store_eids, 4)
        if total_store_eids > 0
        else 1.0
    )
    active_metrics = final_analysis.total_metrics

    if shadow_diagnostic.status != "succeeded" or shadow_diagnostic.analysis is None:
        return PathComparisonMetrics(
            claim_id=final_analysis.claim_id,
            shadow_status=shadow_diagnostic.status,
            active_incident_category=active.incident_category,
            active_relevance_count=len(active_rel),
            active_contradiction_checks=active_contradictions,
            active_valid_citations_only=len(active_invalid) == 0,
            active_store_coverage_ratio=active_coverage,
            active_llm_calls=active_metrics.llm_calls,
            shadow_llm_calls=shadow_diagnostic.llm_calls,
            active_tool_calls=active_metrics.tool_calls_total,
            shadow_tool_calls=shadow_diagnostic.tool_calls_total,
            active_latency_ms=active_metrics.latency_ms,
            shadow_latency_ms=shadow_diagnostic.latency_ms,
            shadow_error_message=shadow_diagnostic.error_message,
            grounding_summary=(
                f"Shadow EvidenceAnalysisAgent did not produce a valid analysis "
                f"(status={shadow_diagnostic.status!r}). Active path remained unaffected."
            ),
        )

    shadow = shadow_diagnostic.analysis
    shadow_rel = {r.evidence_id: r.status for r in shadow.relevance}
    shadow_contradictions = tuple(
        sorted(f.check for f in shadow.findings if f.outcome == "inconsistent")
    )
    shadow_coverage = (
        round(len(set(shadow_rel) & valid_ids) / total_store_eids, 4)
        if total_store_eids > 0
        else 1.0
    )

    shared_eids = sorted(set(active_rel) & set(shadow_rel))
    differences: dict[str, tuple[str, str]] = {}
    matches = 0
    for eid in shared_eids:
        if active_rel[eid] == shadow_rel[eid]:
            matches += 1
        else:
            differences[eid] = (active_rel[eid], shadow_rel[eid])
    agreement_rate = round(matches / len(shared_eids), 4) if shared_eids else 1.0
    cat_match = active.incident_category == shadow.incident_category
    contradiction_match = active_contradictions == shadow_contradictions

    summary = (
        f"Active vs Shadow comparison for {final_analysis.claim_id}: "
        f"category_match={cat_match}, relevance_agreement={agreement_rate:.2%}, "
        f"contradiction_match={contradiction_match}, "
        f"shadow_invalid_ids={len(shadow_diagnostic.invalid_evidence_ids)}, "
        f"llm_calls(active={active_metrics.llm_calls}, shadow={shadow_diagnostic.llm_calls}), "
        f"tool_calls(active={active_metrics.tool_calls_total}, shadow={shadow_diagnostic.tool_calls_total})."
    )

    return PathComparisonMetrics(
        claim_id=final_analysis.claim_id,
        shadow_status="succeeded",
        active_incident_category=active.incident_category,
        shadow_incident_category=shadow.incident_category,
        incident_category_match=cat_match,
        active_relevance_count=len(active_rel),
        shadow_relevance_count=len(shadow_rel),
        relevance_agreement_rate=agreement_rate,
        relevance_differences=differences,
        active_contradiction_checks=active_contradictions,
        shadow_contradiction_checks=shadow_contradictions,
        contradiction_agreement=contradiction_match,
        active_valid_citations_only=len(active_invalid) == 0,
        shadow_valid_citations_only=len(shadow_diagnostic.invalid_evidence_ids) == 0,
        shadow_invalid_evidence_ids=shadow_diagnostic.invalid_evidence_ids,
        active_store_coverage_ratio=active_coverage,
        shadow_store_coverage_ratio=shadow_coverage,
        active_llm_calls=active_metrics.llm_calls,
        shadow_llm_calls=shadow_diagnostic.llm_calls,
        active_tool_calls=active_metrics.tool_calls_total,
        shadow_tool_calls=shadow_diagnostic.tool_calls_total,
        active_latency_ms=active_metrics.latency_ms,
        shadow_latency_ms=shadow_diagnostic.latency_ms,
        shadow_error_message=None,
        grounding_summary=summary,
    )
