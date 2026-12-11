"""Deterministic Python Orchestrator coordinating VeriClaim's end-to-end claim pipeline.

Architectural Invariant (ARCHITECTURE.md):
- Control flow, retries, error states, and human-review escalation are strictly deterministic code.
- The Blind Arbiter stage receives ONLY the validated EvidenceStore object, never raw files.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
from typing import Any

from vericlaim.agents.audio_agent import analyze_audio
from vericlaim.agents.document_agent import analyze_documents
from vericlaim.agents.intake_agent import (
    extract_form_evidences,
    load_policies_index,
    normalize_claim_payload,
)
from vericlaim.agents.vision_agent import analyze_images
from vericlaim.arbiter.blind_arbiter import run_blind_arbiter
from vericlaim.arbiter.citation_guard import (
    CitationValidationError,
    VerifiedCitations,
    compute_verified_payout,
    extract_store_clause_ids,
    verify_arbiter_citations,
)
from vericlaim.arbiter.letter_writer import generate_draft_letter
from vericlaim.config import Settings, get_settings
from vericlaim.fraud.fraud_engine import evaluate_fraud_and_consistency
from vericlaim.llm.groq_client import GroqClient
from vericlaim.models.schemas import (
    CallTelemetry,
    ClaimDecision,
    ErrorCode,
    EvidenceStore,
    PipelineTelemetry,
)
from vericlaim.models.validator import validate_evidence_store
from vericlaim.rag.contract_rag import load_contract_clauses, retrieve_applicable_clauses


def _dedupe_errors(errors: list[ErrorCode]) -> list[ErrorCode]:
    seen: list[ErrorCode] = []
    for e in errors:
        if e not in seen:
            seen.append(e)
    return seen


class _StageClock:
    """Records wall-clock milliseconds per named stage, in order."""

    def __init__(self) -> None:
        self.timings: dict[str, float] = {}
        self._last = time.perf_counter()

    def lap(self, stage: str) -> None:
        now = time.perf_counter()
        self.timings[stage] = round((now - self._last) * 1000.0, 2)
        self._last = now


def _build_telemetry(
    total_ms: float, calls: list[CallTelemetry], stage_timings_ms: dict[str, float] | None = None
) -> PipelineTelemetry:
    p_tok = sum(c.prompt_tokens for c in calls)
    c_tok = sum(c.completion_tokens for c in calls)
    cost = round(sum(c.estimated_cost_usd for c in calls), 7)
    uncached_ms = round(sum(c.api_latency_ms for c in calls), 2)
    return PipelineTelemetry(
        total_latency_ms=round(total_ms, 2),
        uncached_api_latency_ms=uncached_ms,
        total_prompt_tokens=p_tok,
        total_completion_tokens=c_tok,
        total_estimated_cost_usd=cost,
        stage_timings_ms=dict(stage_timings_ms or {}),
        calls=calls,
    )


class VeriClaimOrchestrator:
    """Deterministic multi-stage pipeline transforming a raw claim dossier into a verified decision."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: GroqClient | None = None,
        contract_path: Path | None = None,
        policies_path: Path | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.client = client or GroqClient(self.settings)
        self.contract_path = contract_path or self.settings.default_contract_path
        self.policies_index = load_policies_index(policies_path or self.settings.default_policies_path)
        self.clauses_index = load_contract_clauses(self.contract_path)

    def build_evidence_store(
        self, raw_claim: dict[str, Any], base_dir: Path
    ) -> tuple[EvidenceStore, list[ErrorCode], list[CallTelemetry], dict[str, Any]]:
        """Stages 1-4: Intake -> Specialist Agents -> Fraud/Consistency -> Contract RAG -> Validated EvidenceStore."""
        all_errors: list[ErrorCode] = []
        all_calls: list[CallTelemetry] = []
        clock = _StageClock()

        # Stage 1: Deterministic Intake & Form Validation
        norm_claim, intake_errs, _ = normalize_claim_payload(
            raw_claim, base_dir=base_dir, policies_index=self.policies_index
        )
        all_errors.extend(intake_errs)

        form_evs, form_errs, _ = extract_form_evidences(norm_claim)
        all_errors.extend(form_errs)
        clock.lap("intake")

        # Stage 2: Multimodal Specialist Extraction (Images, Documents/PDFs, Audio).
        # The three specialists are independent (each reads only its own modality), so they run
        # concurrently; results are merged in a FIXED order so evidence ordering stays deterministic.
        specialists = (analyze_images, analyze_documents, analyze_audio)
        if self.settings.max_parallel_calls > 1:
            with ThreadPoolExecutor(max_workers=len(specialists), thread_name_prefix="specialist") as pool:
                futures = [pool.submit(fn, norm_claim.attachments, self.client) for fn in specialists]
                results = [f.result() for f in futures]
        else:
            results = [fn(norm_claim.attachments, self.client) for fn in specialists]
        (img_evs, img_errs, img_calls), (doc_evs, doc_errs, doc_calls), (aud_evs, aud_errs, aud_calls) = results
        for errs, calls in ((img_errs, img_calls), (doc_errs, doc_calls), (aud_errs, aud_calls)):
            all_errors.extend(errs)
            all_calls.extend(calls)

        specialist_evidences = form_evs + img_evs + doc_evs + aud_evs
        clock.lap("specialists")

        # Stage 3: Explainable Cross-Modal Fraud & Consistency Evaluation
        fraud_summary, consistency_summary, diagnostics = evaluate_fraud_and_consistency(
            specialist_evidences, _dedupe_errors(all_errors)
        )
        clock.lap("fraud")

        # Stage 4: Hybrid Lexical + Cloud Reranked Contract RAG
        contract_evs, _, rag_calls = retrieve_applicable_clauses(
            evidences=specialist_evidences,
            fraud=fraud_summary,
            consistency=consistency_summary,
            diagnostics=diagnostics,
            client=self.client,
            contract_path=self.contract_path,
        )
        all_calls.extend(rag_calls)
        clock.lap("rag")

        store = EvidenceStore(
            claim_id=norm_claim.claim_id,
            domain="auto",
            evidences=specialist_evidences + contract_evs,
            fraud=fraud_summary,
            consistency=consistency_summary,
        )
        # Strict JSON Schema gate before crossing the EvidenceStore boundary
        validate_evidence_store(store, self.settings.schema_path)
        clock.lap("schema_gate")
        diagnostics = {**diagnostics, "stage_timings_ms": clock.timings}
        return store, _dedupe_errors(all_errors), all_calls, diagnostics

    def arbitrate_evidence_store(
        self,
        store: EvidenceStore,
        prior_errors: list[ErrorCode] | None = None,
        prior_calls: list[CallTelemetry] | None = None,
        t_start: float | None = None,
        stage_timings_ms: dict[str, float] | None = None,
    ) -> ClaimDecision:
        """Stages 5-6: Blind Arbiter (receives ONLY EvidenceStore) -> Citation & Payout Guard -> Letter."""
        t0 = t_start if t_start is not None else time.perf_counter()
        errors = list(prior_errors or [])
        calls = list(prior_calls or [])
        allowed_clauses = set(self.clauses_index.keys()) | extract_store_clause_ids(store)
        clock = _StageClock()
        clock.timings.update(stage_timings_ms or {})

        # Stage 5: Blind Arbiter + Citation Validation with 1 Controlled Retry
        verified_cites: VerifiedCitations | None = None
        raw_out, tel = run_blind_arbiter(store, self.client)
        if tel:
            calls.append(tel)

        try:
            verified_cites = verify_arbiter_citations(raw_out, store, allowed_clauses)
        except CitationValidationError as first_err:
            errors.append(ErrorCode.CITATION_INVALID)
            raw_retry, tel_retry = run_blind_arbiter(
                store,
                self.client,
                feedback_message=(
                    f"Your previous output failed citation verification: {first_err}. "
                    f"Use ONLY IDs from {sorted(store.evidence_ids())} and {sorted(allowed_clauses)}."
                ),
            )
            if tel_retry:
                calls.append(tel_retry)
            try:
                verified_cites = verify_arbiter_citations(raw_retry, store, allowed_clauses)
                raw_out = raw_retry
            except CitationValidationError:
                # Explicit observable rejection when retry also fails citation validation
                safe_ev = [store.evidences[0].evidence_id] if store.evidences else []
                safe_cl = sorted(extract_store_clause_ids(store))
                verified_cites = VerifiedCitations(
                    evidence_citations=safe_ev, clause_citations=safe_cl
                )
                raw_out.decision = "undetermined"
                raw_out.route = "human_review"
                raw_out.explanation = (
                    f"Arbiter output rejected due to invalid citation ({first_err}); "
                    f"escalated to human review."
                )

        clock.lap("arbiter")

        # Stage 6: Deterministic Safety Guards (never let LLM override mandatory safety/error routing)
        decision = raw_out.decision
        route = raw_out.route
        confidence = raw_out.confidence
        explanation = raw_out.explanation
        store_clauses = extract_store_clause_ids(store)

        is_excluded_case = "C-02" in store_clauses and store.consistency.status == "consistent"
        has_hard_input_error = any(
            e in errors
            for e in (ErrorCode.INVALID_INPUT, ErrorCode.LOW_QUALITY, ErrorCode.EXTRACTION_FAILED)
        )

        if store.fraud.score >= self.settings.fraud_review_threshold or store.consistency.status == "inconsistent":
            decision = "undetermined"
            route = "fraud_review"
        elif is_excluded_case and not has_hard_input_error:
            decision = "not_covered"
            route = "automatic"
        elif has_hard_input_error or store.consistency.status == "ambiguous" or confidence < self.settings.min_auto_confidence:
            decision = "undetermined"
            route = "human_review"

        needs_review = route in {"human_review", "fraud_review"} or decision == "undetermined"
        if needs_review and ErrorCode.NEEDS_HUMAN_REVIEW not in errors:
            errors.append(ErrorCode.NEEDS_HUMAN_REVIEW)

        # Ensure all contract clauses attached to the EvidenceStore are represented in clause_citations
        merged_clauses = list(verified_cites.clause_citations)
        for cid in sorted(store_clauses):
            if cid not in merged_clauses:
                merged_clauses.append(cid)

        # Ensure core non-contract evidence IDs are cited
        merged_evs = list(verified_cites.evidence_citations)
        if not merged_evs:
            merged_evs = [ev.evidence_id for ev in store.evidences if ev.source_type != "contract"][:3]

        combined_citations: list[str] = []
        for item in merged_evs + merged_clauses:
            if item not in combined_citations:
                combined_citations.append(item)

        gross_eur, deductible_eur, eligible_eur = compute_verified_payout(store, decision, route)
        draft_letter = generate_draft_letter(
            store=store,
            decision=decision,
            route=route,
            gross_amount_eur=gross_eur,
            deductible_eur=deductible_eur,
            eligible_amount_eur=eligible_eur,
            clause_citations=merged_clauses,
            evidence_citations=merged_evs,
            explanation=explanation,
        )

        clock.lap("guards_and_letter")
        total_ms = (time.perf_counter() - t0) * 1000.0
        return ClaimDecision(
            claim_id=store.claim_id,
            decision=decision,  # type: ignore[arg-type]
            route=route,  # type: ignore[arg-type]
            fraud_score=store.fraud.score,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=eligible_eur,
            citations=combined_citations,
            clause_citations=merged_clauses,
            evidence_citations=merged_evs,
            confidence=round(confidence, 3),
            needs_human_review=needs_review,
            error_states=_dedupe_errors(errors),
            explanation=explanation,
            draft_letter=draft_letter,
            blind_arbiter_verified=True,
            telemetry=_build_telemetry(total_ms, calls, clock.timings),
        )

    def process_claim(
        self, raw_claim: dict[str, Any], base_dir: Path
    ) -> tuple[EvidenceStore, ClaimDecision]:
        t0 = time.perf_counter()
        store, errors, calls, diagnostics = self.build_evidence_store(raw_claim, base_dir=base_dir)
        decision = self.arbitrate_evidence_store(
            store,
            prior_errors=errors,
            prior_calls=calls,
            t_start=t0,
            stage_timings_ms=diagnostics.get("stage_timings_ms"),
        )
        return store, decision

    def process_claim_file(self, claim_json_path: Path) -> tuple[EvidenceStore, ClaimDecision]:
        raw = json.loads(claim_json_path.read_text(encoding="utf-8"))
        return self.process_claim(raw, base_dir=claim_json_path.parent)
