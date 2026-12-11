"""Orchestrateur multi-agent et multimodal (propriété Yassir)."""

import time
from typing import Any

from vericlaim.adapters import EvidenceAdapter
from vericlaim.agents.generator import GeneratorAgent, GeneratorConfig
from vericlaim.agents.image_analysis import ImageAnalysisAgent
from vericlaim.agents.pdf_analysis import PDFAnalysisAgent
from vericlaim.agents.reflection import ReflectionAgent, ReflectionConfig
from vericlaim.analysis.llm import LLMBackend
from vericlaim.analysis.relevance import classify_evidence_relevance
from vericlaim.analysis.tools import EvidenceToolRegistry
from vericlaim.ingestion import build_claim_evidences, build_evidence_store
from vericlaim.orchestration.llm_config import LLMRuntimeConfig, build_llm_backend
from vericlaim.schemas.agent_contracts import (
    AgentExecutionContext,
    FinalAnalysisResult,
    GeneratorInput,
    GeneratorOutput,
    ReflectionInput,
    ReflectionOutput,
)
from vericlaim.schemas.analysis import AgentExecutionMetrics
from vericlaim.schemas.claim import IngestionError, NormalizedClaim
from vericlaim.schemas.evidence import ConsistencyReport, EvidenceStore, FraudAssessment
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, PDFAnalysisOutput
from vericlaim.validation import EvidenceValidator


def _sum_optional_ints(a: int | None, b: int | None) -> int | None:
    if a is None and b is None:
        return None
    return (a or 0) + (b or 0)


class AgentOrchestrator:
    """Coordonne ingestion multimodale -> Adapter -> outils 1x -> Generator -> Reflection -> Validator."""

    def __init__(
        self,
        generator: GeneratorAgent | None = None,
        reflection: ReflectionAgent | None = None,
        validator: EvidenceValidator | None = None,
        *,
        image_agent: ImageAnalysisAgent | None = None,
        pdf_agent: PDFAnalysisAgent | None = None,
        evidence_adapter: EvidenceAdapter | None = None,
        llm_backend: LLMBackend | None = None,
        llm_config: LLMRuntimeConfig | None = None,
        max_tool_workers: int = 4,
        precompute_independent_tools: bool = True,
    ) -> None:
        if max_tool_workers < 1:
            raise ValueError("max_tool_workers doit être >= 1.")
        if llm_backend is not None and llm_config is not None and llm_config.mode == "deterministic":
            raise ValueError(
                "Configuration contradictoire : llm_backend ne peut pas être injecté avec "
                "llm_config.mode='deterministic'."
            )

        resolved_backend: LLMBackend | None = (
            llm_backend if llm_backend is not None else build_llm_backend(llm_config)
        )
        gen_config = (
            GeneratorConfig(max_validation_retries=llm_config.generator_validation_retries)
            if llm_config is not None
            else None
        )
        ref_config = (
            ReflectionConfig(max_validation_retries=llm_config.reflection_validation_retries)
            if llm_config is not None
            else None
        )

        self._llm_config = llm_config or LLMRuntimeConfig.deterministic()
        self._llm_backend = resolved_backend
        self._generator = generator or GeneratorAgent(backend=resolved_backend, config=gen_config)
        self._reflection = reflection or ReflectionAgent(backend=resolved_backend, config=ref_config)
        self._validator = validator or EvidenceValidator()
        self._image_agent = image_agent or ImageAnalysisAgent()
        self._pdf_agent = pdf_agent or PDFAnalysisAgent()
        self._evidence_adapter = evidence_adapter or EvidenceAdapter()
        self._max_tool_workers = max_tool_workers
        self._precompute_independent_tools = precompute_independent_tools

    @property
    def llm_backend(self) -> LLMBackend | None:
        """Expose the injected LLMBackend (``None`` in default deterministic mode)."""
        return self._llm_backend

    @property
    def llm_config(self) -> LLMRuntimeConfig:
        """Expose the active LLM runtime configuration (credential-safe via ``safe_metadata()``)."""
        return self._llm_config

    def run_from_claim(
        self,
        claim: NormalizedClaim,
        *,
        task_instructions: str = "",
    ) -> FinalAnalysisResult:
        """Construit l'EvidenceStore depuis un NormalizedClaim puis exécute le pipeline."""
        store = build_evidence_store(claim)
        return self.run(claim, store, task_instructions=task_instructions)

    def run_multimodal_with_diagnostics(
        self,
        claim: NormalizedClaim,
        *,
        task_instructions: str = "",
    ) -> tuple[
        FinalAnalysisResult,
        tuple[ImageAnalysisOutput, ...],
        tuple[PDFAnalysisOutput, ...],
    ]:
        """Exécute le pipeline multimodal complet et retourne aussi les sorties brutes Image/PDF.

        Préserve strictement l'ordre d'exécution existant (PDF -> Image -> EvidenceAdapter -> run)
        afin de permettre l'évaluation aval de la suffisance documentaire sans modifier les contrats partagés.
        """
        if not isinstance(claim, NormalizedClaim):
            raise IngestionError("invalid_input", "Un NormalizedClaim valide est requis.")

        base_issues: list[str] = []
        base_store = EvidenceStore(
            claim_id=claim.claim_id,
            domain=claim.domain,
            evidences=build_claim_evidences(claim),
            fraud=FraudAssessment(score=0.0, signals=[]),
            consistency=ConsistencyReport(status="consistent", issues=[]),
        )

        # Classification et exécution indépendante des modalités PDF/Document et Image
        pdf_outputs: list[PDFAnalysisOutput] = []
        estimate_attachments = claim.repair_estimate_attachments
        if not estimate_attachments:
            base_issues.append("No repair estimate attachment provided.")
        else:
            for att in estimate_attachments:
                pdf_outputs.append(
                    self._pdf_agent.analyze(att.resolved_path, source_ref=att.filename)
                )

        image_outputs: list[ImageAnalysisOutput] = []
        for att in claim.image_attachments:
            image_outputs.append(
                self._image_agent.analyze(att.resolved_path, source_ref=att.filename)
            )

        for att in claim.missing_attachments:
            if att.attachment_type != "pdf":
                base_issues.append(f"Missing referenced attachment: {att.original_path}")

        if base_issues:
            base_store = base_store.model_copy(
                update={
                    "consistency": ConsistencyReport(
                        status="ambiguous",
                        issues=base_issues,
                    )
                }
            )

        enriched_store = self._evidence_adapter.merge_into_store(
            base_store,
            image_outputs=image_outputs,
            pdf_outputs=pdf_outputs,
        )
        final_result = self.run(claim, enriched_store, task_instructions=task_instructions)
        return final_result, tuple(image_outputs), tuple(pdf_outputs)

    def run_multimodal_from_claim(
        self,
        claim: NormalizedClaim,
        *,
        task_instructions: str = "",
    ) -> FinalAnalysisResult:
        """Exécute le pipeline complet : agents multimodaux -> EvidenceAdapter -> raisonnement -> validation."""
        final_result, _, _ = self.run_multimodal_with_diagnostics(
            claim, task_instructions=task_instructions
        )
        return final_result

    def run(
        self,
        claim: NormalizedClaim,
        store: EvidenceStore,
        *,
        task_instructions: str = "",
    ) -> FinalAnalysisResult:
        if not isinstance(claim, NormalizedClaim):
            raise IngestionError("invalid_input", "Un NormalizedClaim valide est requis.")
        if not isinstance(store, EvidenceStore):
            raise IngestionError("invalid_input", "Un EvidenceStore valide est requis.")
        if claim.claim_id != store.claim_id:
            raise IngestionError(
                "invalid_input",
                f"Incohérence d'identifiant : claim={claim.claim_id} vs store={store.claim_id}.",
                source_ref=store.claim_id,
            )

        t_start = time.perf_counter()
        claim_copy = claim.model_copy(deep=True)
        store_copy = store.model_copy(deep=True)

        # Exécuter les outils Python applicables une seule fois
        registry = EvidenceToolRegistry(claim_copy, store_copy)
        applicable_tools = registry.applicable_tool_schemas()
        applicable_names = {t["function"]["name"] for t in applicable_tools}
        tool_batch = self._plan_tool_batch(claim_copy, store_copy, applicable_names)

        tool_results: dict[str, dict[str, Any]] = {}
        if tool_batch:
            batch_out = registry.execute_batch(tool_batch, max_workers=self._max_tool_workers)
            tool_results = {name: res for (name, _), res in zip(tool_batch, batch_out)}
        tool_calls_used = [call["tool"] for call in registry.calls]

        context = AgentExecutionContext(
            claim_id=claim_copy.claim_id,
            claim=claim_copy,
            evidence_store=store_copy,
            tool_results=tool_results,
            tool_calls_used=tool_calls_used,
            precomputed=self._precompute_independent_tools,
            task_instructions=task_instructions,
        )

        generator_output = self._generator.run(
            GeneratorInput(context=context.model_copy(deep=True))
        )

        # Une passe unique de réflexion, sans ré-exécution d'outils
        reflection_output = self._reflection.run(
            ReflectionInput(
                context=context.model_copy(deep=True),
                generator_output=generator_output.model_copy(deep=True),
            )
        )

        total_metrics = self._aggregate_metrics(
            registry=registry,
            generator_output=generator_output,
            reflection_output=reflection_output,
            total_latency_ms=round((time.perf_counter() - t_start) * 1000, 2),
        )
        return self._validator.build_final_result(
            context=context,
            generator_output=generator_output,
            reflection_output=reflection_output,
            total_metrics=total_metrics,
        )

    def _plan_tool_batch(
        self,
        claim: NormalizedClaim,
        store: EvidenceStore,
        applicable_names: set[str],
    ) -> list[tuple[str, dict[str, Any] | None]]:
        calls: list[tuple[str, dict[str, Any] | None]] = []
        if "analyze_text_lexically" in applicable_names and claim.incident.description.strip():
            calls.append(("analyze_text_lexically", {"text": claim.incident.description}))

        if self._precompute_independent_tools:
            _, prelim_relevance = classify_evidence_relevance(store)
            prelim_map = {r.evidence_id: r.status for r in prelim_relevance}
            has_relevant_pdf = any(
                ev.source_type == "pdf" and prelim_map.get(ev.evidence_id) == "relevant"
                for ev in store.evidences
            )
            has_relevant_image = any(
                ev.source_type == "image" and prelim_map.get(ev.evidence_id) == "relevant"
                for ev in store.evidences
            )
            if "get_svg_analysis" in applicable_names and has_relevant_image:
                calls.append(("get_svg_analysis", {}))
            if has_relevant_pdf:
                for tool_name in ("compare_dates", "compare_amounts"):
                    if tool_name in applicable_names:
                        calls.append((tool_name, {}))
            if "compare_damage_locations" in applicable_names and (
                has_relevant_pdf or has_relevant_image
            ):
                calls.append(("compare_damage_locations", {}))
        else:
            for tool_name in (
                "get_svg_analysis",
                "compare_dates",
                "compare_amounts",
                "compare_damage_locations",
            ):
                if tool_name in applicable_names:
                    calls.append((tool_name, {}))
        return calls

    @staticmethod
    def _aggregate_metrics(
        *,
        registry: EvidenceToolRegistry,
        generator_output: GeneratorOutput,
        reflection_output: ReflectionOutput,
        total_latency_ms: float,
    ) -> AgentExecutionMetrics:
        g = generator_output.metrics or AgentExecutionMetrics()
        r = reflection_output.metrics or AgentExecutionMetrics()
        return AgentExecutionMetrics(
            llm_calls=g.llm_calls + r.llm_calls,
            prompt_tokens=_sum_optional_ints(g.prompt_tokens, r.prompt_tokens),
            completion_tokens=_sum_optional_ints(g.completion_tokens, r.completion_tokens),
            latency_ms=total_latency_ms,
            http_429_count=g.http_429_count + r.http_429_count,
            rate_limit_retries=g.rate_limit_retries + r.rate_limit_retries,
            validation_retries=g.validation_retries + r.validation_retries,
            tool_calls_total=len(registry.calls),
            parallel_tool_calls=registry.parallel_tool_calls,
            cache_hits=registry.cache_hits,
            tool_execution_ms=registry.tool_execution_ms,
            context_chars=g.context_chars + r.context_chars,
        )

