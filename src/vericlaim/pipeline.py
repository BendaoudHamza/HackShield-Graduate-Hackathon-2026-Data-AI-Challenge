"""Chaine complete : extraction -> regles -> fraude -> coherence -> garde-fou -> arbitre -> citations -> JSON."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .arbiter import arbiter
from .evidence_store import save_store, validate_citations
from .fraud import check_consistency, compute_fraud
from .garde_fou import expected_decision
from .llm import LLM, text_from_env
from .loader import REPO_ROOT, load_clauses
from .orchestrator import BuildResult
from .retrieval import retrieve_clauses
from .rules import apply_rules
from .schemas import Decision

RESULTS_DIR = REPO_ROOT / "results"


def decide(built: BuildResult, llm: Optional[LLM] = None, out_dir: Optional[Path] = None) -> Decision:
    store = built.store
    store.fraud = compute_fraud(store)
    store.consistency = check_consistency(store)
    rules = apply_rules(store)
    error = built.validation.error_state or (built.errors[0].state if built.errors else None)
    clauses = load_clauses()
    verdict = expected_decision(store, rules, error)
    required = [c for c in verdict.citations if c.startswith("C-")]
    selected = retrieve_clauses(store, clauses, required, verdict.reason)  # RAG : le LLM ne voit que ces clauses
    decision = arbiter(store, selected, rules, verdict, llm)
    validate_citations(decision.citations, store, clauses)  # dernier filet : leve si citation inventee
    if out_dir:
        save_store(store, out_dir / store.claim_id / "evidence_store.json")
        (out_dir / store.claim_id / "decision.json").write_text(
            decision.model_dump_json(indent=2), encoding="utf-8"
        )
    return decision


def run_claim(claim_id: str, out_dir: Optional[Path] = RESULTS_DIR, use_llm: bool = True) -> Decision:
    from .orchestrator import build_store_for

    return decide(build_store_for(claim_id), text_from_env() if use_llm else None, out_dir)
