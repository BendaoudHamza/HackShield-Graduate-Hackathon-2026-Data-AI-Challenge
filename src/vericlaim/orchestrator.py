"""Deterministic Python orchestrator coordinating VeriClaim multimodal specialists and blind arbiter."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Callable

from vericlaim.agents.arbiter import arbitrate
from vericlaim.agents.consistency_auditor import audit_consistency
from vericlaim.agents.document_agent import DocumentAnalysisOutput, analyze_documents
from vericlaim.agents.form_agent import analyze_form_and_policy
from vericlaim.agents.image_agent import ImageAnalysisOutput, analyze_images
from vericlaim.agents.intake import validate_intake
from vericlaim.agents.letter_drafter import draft_letter
from vericlaim.config import Settings
from vericlaim.fraud.fraud_aggregator import evaluate_fraud
from vericlaim.rag.contract_rag import ContractRAG
from vericlaim.schemas import (
    ClaimInput,
    DecisionResult,
    ErrorState,
    EvidenceItem,
    EvidenceStore,
    PolicyInput,
    StageTelemetry,
)
from vericlaim.validation.citations import validate_citations


def load_policies_map(policies_path: Path) -> dict[str, PolicyInput]:
    """Load synthetic policies JSON keyed by policy_id."""
    if not policies_path.is_file():
        return {}
    raw = json.loads(policies_path.read_text(encoding="utf-8"))
    return {p["policy_id"]: PolicyInput.model_validate(p) for p in raw}


def load_synthetic_cases(repo_root: Path) -> list[tuple[ClaimInput, PolicyInput | None]]:
    """Load data/sample-claim and data/synthetic-dataset cases cleanly."""
    cases: list[tuple[ClaimInput, PolicyInput | None]] = []

    sample_dir = repo_root / "data" / "sample-claim"
    sample_claim_path = sample_dir / "claim.json"
    if sample_claim_path.is_file():
        raw = json.loads(sample_claim_path.read_text(encoding="utf-8"))
        c = ClaimInput.model_validate({**raw, "base_dir": str(sample_dir)})
        cases.append((c, c.policy))

    syn_dir = repo_root / "data" / "synthetic-dataset"
    claims_path = syn_dir / "claims.json"
    policies = load_policies_map(syn_dir / "policies.json")
    if claims_path.is_file():
        raw_claims = json.loads(claims_path.read_text(encoding="utf-8"))
        for rc in raw_claims:
            pol = policies.get(rc.get("policy_id", ""))
            c = ClaimInput.model_validate({**rc, "base_dir": str(syn_dir), "policy": pol})
            cases.append((c, pol))

    return cases


class ClaimOrchestrator:
    """Deterministic async orchestrator enforcing the EvidenceStore boundary."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self.rag = ContractRAG(self.settings.default_contract_path)

    async def process_claim(
        self,
        claim: ClaimInput,
        policy: PolicyInput | None = None,
        inject_bad_citation: bool = False,
        arbiter_hook: Callable[..., DecisionResult] | None = None,
    ) -> DecisionResult:
        """Execute all pipeline stages deterministically with explicit error states and citation validation."""
        t_start = time.perf_counter()
        telemetry: list[StageTelemetry] = []
        error_states: list[ErrorState] = []

        resolved_policy = policy or claim.policy
        base_dir = Path(claim.base_dir) if claim.base_dir else None

        # Stage 1: Intake & Domain Classification
        t0 = time.perf_counter()
        intake = validate_intake(claim, resolved_policy, base_dir=base_dir)
        error_states.extend(intake.errors)
        telemetry.append(
            StageTelemetry(
                stage="intake_and_classification",
                status="ok" if intake.valid else "failed",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                details=f"domain={intake.predicted_domain} (conf={intake.domain_confidence:.2f})"
                + (f"; issues={intake.issues}" if intake.issues else ""),
            )
        )

        # Stage 2: Parallel Specialist Agents
        t0 = time.perf_counter()
        if intake.valid:
            form_task = asyncio.to_thread(analyze_form_and_policy, claim, resolved_policy)
            doc_task = asyncio.to_thread(analyze_documents, claim.normalized_attachments(), base_dir)
            img_task = asyncio.to_thread(
                analyze_images,
                claim.normalized_attachments(),
                base_dir,
                self.settings.vehide_model_path,
            )
            form_evs, doc_out, img_out = await asyncio.gather(form_task, doc_task, img_task)
        else:
            form_evs = [
                EvidenceItem(
                    evidence_id="ev-form-intake-error",
                    source_type="form",
                    source_ref=f"claim:{claim.claim_id}#intake",
                    claim="; ".join(intake.issues) or "Intake validation failed.",
                    confidence=1.0,
                    attributes={"predicted_domain": intake.predicted_domain},
                )
            ]
            doc_out = DocumentAnalysisOutput(evidences=[], error_states=[], issues=[])
            img_out = ImageAnalysisOutput(evidences=[], error_states=[], issues=[])

        error_states.extend(doc_out.error_states)
        error_states.extend(img_out.error_states)
        all_evidences = list(form_evs) + list(doc_out.evidences) + list(img_out.evidences)
        telemetry.append(
            StageTelemetry(
                stage="parallel_specialists",
                status="warning" if (doc_out.error_states or img_out.error_states) else "ok",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                details=f"extracted {len(all_evidences)} evidence items",
            )
        )

        # Stage 3: Build & JSON-Schema-Validate initial EvidenceStore
        t0 = time.perf_counter()
        store = EvidenceStore(
            claim_id=claim.claim_id,
            domain="auto",
            evidences=all_evidences,
        )
        store.validate_against_json_schema(self.settings.evidence_schema_path)
        telemetry.append(
            StageTelemetry(
                stage="evidence_store_build",
                status="ok",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                details="validated against contracts/evidence-store.schema.json",
            )
        )

        # Stage 4: Downstream Blind Analysis (Fraud, Consistency, Contract RAG) over EvidenceStore ONLY
        t0 = time.perf_counter()
        unique_errors = list(dict.fromkeys(error_states))
        fraud_assessment, consistency_summary = await asyncio.gather(
            asyncio.to_thread(
                evaluate_fraud,
                store,
                self.settings.fraud_model_path,
                self.settings.fraud_medium_threshold,
                self.settings.fraud_high_threshold,
            ),
            asyncio.to_thread(audit_consistency, store, unique_errors),
        )
        store.fraud = fraud_assessment.summary
        store.consistency = consistency_summary

        retrieved_clauses = self.rag.retrieve(store, top_k=5)
        contract_evs = self.rag.to_evidence_items(retrieved_clauses)
        existing_ids = store.evidence_ids()
        for cev in contract_evs:
            if cev.evidence_id not in existing_ids:
                store.evidences.append(cev)
                existing_ids.add(cev.evidence_id)

        store.validate_against_json_schema(self.settings.evidence_schema_path)
        telemetry.append(
            StageTelemetry(
                stage="rag_fraud_consistency",
                status="ok",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                details=f"fraud={fraud_assessment.summary.score:.2f} ({fraud_assessment.risk_level}), consistency={consistency_summary.status}",
            )
        )

        # Stage 5: Blind Arbiter + 3-Level Citation Validator (with retry on citation_invalid)
        t0 = time.perf_counter()
        arb_fn = arbiter_hook or arbitrate
        decision = arb_fn(store, retrieved_clauses, fraud_assessment, unique_errors)
        if inject_bad_citation:
            decision.citations.append("ev-hallucinated-999")

        cit_report = validate_citations(decision, store, self.rag.valid_clause_ids)
        if not cit_report.valid:
            # Explicit observable rejection + controlled regeneration attempt
            if ErrorState.CITATION_INVALID not in unique_errors:
                unique_errors.append(ErrorState.CITATION_INVALID)
            if not inject_bad_citation:
                # Retry cleanly via deterministic arbiter
                decision = arbitrate(store, retrieved_clauses, fraud_assessment, unique_errors)
                cit_report = validate_citations(decision, store, self.rag.valid_clause_ids)
            if not cit_report.valid:
                # Filter out invalid IDs and force human review with valid C-03 grounding
                valid_cites = [
                    c for c in decision.citations
                    if c not in set(cit_report.invalid_ids) and not c.startswith("C-")
                ]
                if "C-03" in self.rag.valid_clause_ids:
                    valid_cites.append("C-03")
                if ErrorState.NEEDS_HUMAN_REVIEW not in unique_errors:
                    unique_errors.append(ErrorState.NEEDS_HUMAN_REVIEW)
                decision.decision = "undetermined"
                decision.route = "human_review"
                decision.needs_human_review = True
                decision.eligible_amount_eur = None
                decision.citations = valid_cites or [store.evidences[0].evidence_id]
                decision.error_states = unique_errors
                decision.explanation = (
                    "Citation validation failed ("
                    + "; ".join(cit_report.issues)
                    + "); unsafe output rejected and escalated to human review."
                )
                cit_report = validate_citations(decision, store, self.rag.valid_clause_ids)

        decision.citation_validation = cit_report
        decision.error_states = list(dict.fromkeys(decision.error_states + unique_errors))
        telemetry.append(
            StageTelemetry(
                stage="blind_arbiter_and_citations",
                status="warning" if ErrorState.CITATION_INVALID in decision.error_states else "ok",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                details=f"decision={decision.decision}, route={decision.route}, citations_valid={cit_report.valid}",
            )
        )

        # Stage 6: Output Letter Drafting
        t0 = time.perf_counter()
        decision.letter = await asyncio.to_thread(
            draft_letter,
            decision,
            self.settings.llm_mode,
            self.settings.ollama_url,
            self.settings.llm_model,
        )
        telemetry.append(
            StageTelemetry(
                stage="letter_drafting",
                status="ok",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                details=f"mode={self.settings.llm_mode}",
            )
        )

        decision.stage_telemetry = telemetry
        decision.total_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        decision.estimated_cost_usd = 0.0  # 100% local execution
        return decision
