"""Deterministic async orchestrator coordinating specialists, RAG, auditor, and Blind Arbitrator."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from vericlaim.arbitrator import BlindArbitrator, CitationValidator, SettlementLetterWriter
from vericlaim.auditor import ConsistencyAuditor
from vericlaim.config import Settings, get_settings
from vericlaim.fraud import FraudScorer
from vericlaim.ingestion import InvalidClaimInputError, normalize_claim_payload
from vericlaim.llm import LiteLLMClient
from vericlaim.rag import HybridContractRAG
from vericlaim.schemas import (
    ClaimBundle,
    CoverageDecision,
    DecisionOutput,
    ErrorState,
    EvidenceStore,
    FraudRiskLevel,
    PipelineResult,
    RouteDecision,
    StageTelemetry,
    validate_against_contract_schema,
)
from vericlaim.specialists import (
    AudioStatementSpecialist,
    DocumentSpecialist,
    FormAndPolicySpecialist,
    ImageDamageSpecialist,
)
from vericlaim.storage import SQLiteClaimStore
from vericlaim.telemetry import TelemetryLogger


class VeriClaimOrchestrator:
    """Deterministic Python coordinator enforcing the Blind Arbitrator boundary."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        persist: bool = True,
    ) -> None:
        self.settings = settings or get_settings()
        self.llm_client = LiteLLMClient(self.settings)
        self.form_specialist = FormAndPolicySpecialist()
        self.image_specialist = ImageDamageSpecialist(self.llm_client, settings=self.settings)
        self.document_specialist = DocumentSpecialist(self.llm_client)
        self.audio_specialist = AudioStatementSpecialist(self.llm_client)
        self.auditor = ConsistencyAuditor()
        self.fraud_scorer = FraudScorer(self.settings)
        self.validator = CitationValidator()
        self.arbitrator = BlindArbitrator(
            llm_client=self.llm_client,
            validator=self.validator,
            settings=self.settings,
        )
        self.letter_writer = SettlementLetterWriter(self.llm_client)
        self.persist = persist
        self.store = SQLiteClaimStore(self.settings.sqlite_path) if persist else None
        self.telemetry = TelemetryLogger(self.settings.telemetry_path) if persist else None

    def _invalid_input_result(
        self,
        claim_id: str,
        reason: str,
        *,
        latency_ms: float,
    ) -> PipelineResult:
        decision = DecisionOutput(
            claim_id=claim_id,
            decision=CoverageDecision.UNDETERMINED,
            route=RouteDecision.HUMAN_REVIEW,
            fraud_score=0.0,
            fraud_risk=FraudRiskLevel.UNKNOWN,
            fraud_signals=[],
            eligible_amount_eur=None,
            citations=[],
            confidence=0.0,
            needs_human_review=True,
            explanation=f"Entree invalide ({ErrorState.INVALID_INPUT.value}) : {reason}",
        )
        return PipelineResult(
            claim_id=claim_id,
            decision=decision,
            evidence_store=None,
            error_states=[ErrorState.INVALID_INPUT, ErrorState.NEEDS_HUMAN_REVIEW],
            error_details=[reason],
            total_latency_ms=latency_ms,
            stage_telemetry=[
                StageTelemetry(
                    stage="ingestion",
                    status="error",
                    latency_ms=latency_ms,
                    error_state=ErrorState.INVALID_INPUT,
                    detail=reason,
                )
            ],
        )

    async def process_raw_payload(
        self,
        raw_claim: dict[str, Any],
        *,
        base_dir: Path,
        policies_by_id: dict[str, dict[str, Any]] | None = None,
        contract_path: Path | None = None,
    ) -> PipelineResult:
        """Ingest a raw JSON dict safely, catching invalid_input errors cleanly."""
        start = time.perf_counter()
        try:
            bundle = normalize_claim_payload(
                raw_claim,
                base_dir=base_dir,
                policies_by_id=policies_by_id,
                contract_path=contract_path,
            )
        except InvalidClaimInputError as exc:
            return self._invalid_input_result(
                exc.claim_id,
                str(exc),
                latency_ms=(time.perf_counter() - start) * 1000.0,
            )
        return await self.process_bundle(bundle)

    async def process_bundle(self, bundle: ClaimBundle) -> PipelineResult:
        """Execute full deterministic pipeline on a normalized ClaimBundle."""
        total_start = time.perf_counter()
        telemetry: list[StageTelemetry] = []
        error_states: list[ErrorState] = []
        error_details: list[str] = []

        # 1. Parallel specialist execution via structured concurrency
        async with asyncio.TaskGroup() as tg:
            form_task = tg.create_task(self.form_specialist.extract(bundle))
            img_task = tg.create_task(self.image_specialist.extract(bundle))
            doc_task = tg.create_task(self.document_specialist.extract(bundle))
            audio_task = tg.create_task(self.audio_specialist.extract(bundle))

        evidences = []
        for res in (
            form_task.result(),
            img_task.result(),
            doc_task.result(),
            audio_task.result(),
        ):
            evidences.extend(res.evidences)
            telemetry.extend(res.telemetry)
            for err in res.error_states:
                if err not in error_states:
                    error_states.append(err)
            error_details.extend(res.notes)

        # 2. Hybrid Contract RAG retrieval (with optional FreeLLMAPI dense embeddings)
        rag_start = time.perf_counter()
        contract_path = bundle.contract_path or self.settings.default_contract_path
        rag = HybridContractRAG(contract_path)
        rag_query = (
            f"{bundle.incident.incident_type} {bundle.incident.description} "
            f"deductible collision mechanical failure evidence fraud"
        )
        retrieved_clauses, used_dense_rag = await rag.retrieve_async(
            rag_query, llm_client=self.llm_client, top_k=5
        )
        telemetry.append(
            StageTelemetry(
                stage="contract_rag",
                status="ok",
                latency_ms=(time.perf_counter() - rag_start) * 1000.0,
                used_llm=used_dense_rag,
            )
        )

        # 3. Cross-claim perceptual/SHA image reuse check via SQLite + Consistency & Fraud.
        # Must populate `duplicate_of_claim_ids` BEFORE ConsistencyAuditor scores reuse.
        img_hash_records: list[tuple[str, str, str]] = []
        if self.store is not None:
            for ev in evidences:
                if ev.source_type.value == "image":
                    sha = ev.attributes.get("image_sha256")
                    ph = ev.attributes.get("image_phash")
                    if isinstance(sha, str) and isinstance(ph, str) and (sha or ph):
                        img_hash_records.append((ev.evidence_id, sha, ph))
                        matches = self.store.find_similar_images(
                            sha,
                            ph,
                            exclude_claim_id=bundle.claim_id,
                            max_hamming=self.settings.phash_hamming_threshold,
                        )
                        if matches:
                            ev.attributes["duplicate_of_claim_ids"] = [
                                str(m["claim_id"]) for m in matches
                            ]
                            ev.attributes["duplicate_image_matches"] = matches

        audit_ctx = self.auditor.audit(evidences, error_states=error_states)
        fraud_assessment, _, fraud_telemetry = await self.fraud_scorer.score_async(
            audit_ctx, evidences, llm_client=self.llm_client
        )
        telemetry.append(fraud_telemetry)

        # 4. Build and schema-validate EvidenceStore (boundary before Blind Arbitrator)
        evidence_store = EvidenceStore(
            claim_id=bundle.claim_id,
            domain="auto",
            evidences=evidences,
            fraud=fraud_assessment,
            consistency=audit_ctx.assessment,
        )
        validate_against_contract_schema(evidence_store, self.settings.schema_path)

        # 5. Strictly Blind Arbitration: signature accepts ONLY EvidenceStore + PolicyClauses
        # (no ClaimBundle, file paths, or raw bytes can cross this architectural boundary).
        decision, cit_validation, retries, arb_telemetry, cit_err = await self.arbitrator.arbitrate(
            evidence_store,
            retrieved_clauses,
        )
        telemetry.extend(arb_telemetry)
        if cit_err is not None and cit_err not in error_states:
            error_states.append(cit_err)

        if decision.needs_human_review and ErrorState.NEEDS_HUMAN_REVIEW not in error_states:
            error_states.append(ErrorState.NEEDS_HUMAN_REVIEW)

        # 6. Grounded output letter
        draft_letter, letter_telemetry = await self.letter_writer.write(decision)
        telemetry.append(letter_telemetry)

        total_latency_ms = (time.perf_counter() - total_start) * 1000.0
        total_cost_usd = sum(t.cost_usd for t in telemetry)

        result = PipelineResult(
            claim_id=bundle.claim_id,
            decision=decision,
            evidence_store=evidence_store,
            retrieved_clauses=retrieved_clauses,
            error_states=error_states,
            error_details=[d for d in error_details if d],
            citation_validation=cit_validation,
            draft_letter=draft_letter,
            stage_telemetry=telemetry,
            total_latency_ms=round(total_latency_ms, 2),
            total_cost_usd=round(total_cost_usd, 6),
            schema_retries=retries,
        )

        if self.store is not None:
            self.store.save_result(result)
            if img_hash_records:
                self.store.record_image_hashes(bundle.claim_id, img_hash_records)
        if self.telemetry is not None:
            self.telemetry.log_run(result)
        return result
