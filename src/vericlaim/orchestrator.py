"""Deterministic Orchestrator: pure Python control flow, error handling, and safety guards."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .arbiter import run_blind_arbiter, validate_citations
from .config import Settings, get_settings
from .contract import evaluate_contract, load_contract_clauses
from .extractors import run_all_extractors
from .fraud import analyze_fraud_and_consistency
from .schemas import DecisionOutput, EvidenceStore


def process_claim(
    claim_data: dict[str, Any],
    policy_data: dict[str, Any],
    base_dir: Path,
    contract_md_path: Path,
    settings: Settings | None = None,
    source_name: str = "claim.json",
) -> tuple[DecisionOutput, EvidenceStore]:
    """End-to-end deterministic VeriClaim pipeline."""
    start = time.perf_counter()
    cfg = settings or get_settings()

    # 1. Input validation
    claim_id = str(claim_data.get("claim_id") or "").strip()
    if not claim_id or not isinstance(claim_data.get("incident"), dict):
        empty_store = EvidenceStore(claim_id=claim_id or "UNKNOWN")
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return (
            DecisionOutput(
                claim_id=empty_store.claim_id,
                decision="undetermined",
                route="human_review",
                fraud_score=0.0,
                fraud_risk="unknown",
                fraud_signals=[],
                eligible_amount_eur=None,
                citations=[],
                confidence=0.0,
                needs_human_review=True,
                explanation="Dossier entrant invalide : champ claim_id ou incident manquant.",
                error_state="invalid_input",
                latency_ms=elapsed,
                mode="fallback_deterministic",
            ),
            empty_store,
        )

    # 2. Specialist extractors (Form + Document + Image)
    extraction = run_all_extractors(claim_data, base_dir=base_dir, settings=cfg, source_name=source_name)

    # 3. Contract reasoner (clauses & policy)
    clauses = load_contract_clauses(contract_md_path)
    contract_evidences = evaluate_contract(
        policy=policy_data,
        evidences=extraction.evidences,
        clauses=clauses,
        has_estimate_document=extraction.has_estimate_document,
        missing_files=extraction.missing_files,
    )
    all_evidences = extraction.evidences + contract_evidences

    # 4. Fraud & Consistency auditor
    fraud, consistency, extra_clause_evidences = analyze_fraud_and_consistency(
        evidences=all_evidences,
        clauses=clauses,
        has_estimate_document=extraction.has_estimate_document,
        missing_files=extraction.missing_files,
    )
    all_evidences.extend(extra_clause_evidences)

    # 5. Build validated EvidenceStore (strict boundary before Arbiter)
    evidence_store = EvidenceStore(
        claim_id=claim_id,
        domain="auto",
        evidences=all_evidences,
        fraud=fraud,
        consistency=consistency,
    )

    # 6. Call Blind Arbiter (ONLY receives EvidenceStore, never raw files)
    arbiter_decision, mode = run_blind_arbiter(evidence_store, settings=cfg)

    # 7. Deterministic Citation Validator (rejects hallucinated citations)
    # Normalize contract evidence_ids (e.g. "ev-contract-c-02") to also include their clause_id ("C-02")
    ev_by_id = {ev.evidence_id: ev for ev in evidence_store.evidences}
    normalized_citations: list[str] = []
    for cit in arbiter_decision.citations:
        if cit not in normalized_citations:
            normalized_citations.append(cit)
        ev = ev_by_id.get(cit)
        if ev and isinstance(ev.attributes.get("clause_id"), str):
            cid = ev.attributes["clause_id"]
            if cid not in normalized_citations:
                normalized_citations.append(cid)

    citations_ok, invalid_citations = validate_citations(normalized_citations, evidence_store)
    error_state = None
    final_decision = arbiter_decision.decision
    final_route = arbiter_decision.route
    final_needs_human = arbiter_decision.needs_human_review
    final_explanation = arbiter_decision.explanation
    final_citations = normalized_citations

    if not citations_ok:
        error_state = "citation_invalid"
        final_decision = "undetermined"
        final_route = "human_review"
        final_needs_human = True
        final_explanation = (
            f"Sortie rejetee : citation(s) invalide(s) absente(s) de l'EvidenceStore : {invalid_citations}. "
            "Transfert obligatoire en revue humaine."
        )
        final_citations = [c for c in arbiter_decision.citations if c in evidence_store.valid_citation_ids()]

    # 8. Deterministic Safety Overrides (LLM can never bypass fraud/missing-evidence human review)
    elif fraud.risk_level == "high" or consistency.status == "inconsistent":
        final_decision = "undetermined"
        final_route = "fraud_review"
        final_needs_human = True
        error_state = "needs_human_review"
    elif consistency.status == "ambiguous" or extraction.missing_files:
        final_decision = "undetermined"
        final_route = "human_review"
        final_needs_human = True
        error_state = "needs_human_review"
    elif extraction.errors:
        final_decision = "undetermined"
        final_route = "human_review"
        final_needs_human = True
        error_state = "extraction_failed"

    elapsed = round((time.perf_counter() - start) * 1000, 2)
    output = DecisionOutput(
        claim_id=claim_id,
        decision=final_decision,
        route=final_route,
        fraud_score=fraud.score,
        fraud_risk=fraud.risk_level,
        fraud_signals=fraud.signals,
        eligible_amount_eur=arbiter_decision.eligible_amount_eur if final_decision == "covered" else (
            0.0 if final_decision == "not_covered" else None
        ),
        citations=final_citations,
        confidence=arbiter_decision.confidence,
        needs_human_review=final_needs_human,
        explanation=final_explanation,
        letter_draft=arbiter_decision.letter_draft,
        error_state=error_state,
        latency_ms=elapsed,
        mode=mode,
    )
    return output, evidence_store
