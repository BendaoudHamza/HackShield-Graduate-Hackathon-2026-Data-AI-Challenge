"""Évaluation en direct de l'EvidenceAnalysisAgent contre le fournisseur LLM configuré dans .env."""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from vericlaim.analysis.agent import EvidenceAnalysisAgent
from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.analysis.llm import OpenAICompatibleLLMBackend
from vericlaim.ingestion import build_evidence_store, load_sample_claim, load_synthetic_claim

REFORMULATIONS = {
    "REF-PORTE-GAUCHE": "Porte avant gauche endommagée.",
    "REF-COTE-CONDUCTEUR": "Impact sur le côté conducteur, au niveau de la porte avant.",
    "REF-LATERAL-GAUCHE": "Dégâts de carrosserie sur la partie latérale gauche.",
}

DEFAULT_CASES = (
    "CLM-SYN-001",
    "CLM-SYN-002",
    "CLM-SYN-003",
    "CLM-SYN-004",
    *REFORMULATIONS.keys(),
)


def _build_case(case_name: str, claims_path: Path, policies_path: Path):
    if case_name in REFORMULATIONS:
        claim = load_sample_claim(Path("data/sample-claim/claim.json"))
        claim.incident.description = REFORMULATIONS[case_name]
        store = build_evidence_store(claim)
        return claim, store
    claim = load_synthetic_claim(case_name, claims_path, policies_path)
    store = build_evidence_store(claim)
    return claim, store


def _check_semantic_expectation(case_name: str, status: str, rel_map: dict[str, str]) -> tuple[bool, str]:
    if case_name == "CLM-SYN-001":
        ok = status == "consistent" and all(v == "relevant" for v in rel_map.values())
        return ok, "attendu consistent et toutes preuves relevant"
    if case_name == "CLM-SYN-002":
        ok = status == "ambiguous"
        return ok, "attendu ambiguous (preuves insuffisantes)"
    if case_name == "CLM-SYN-003":
        ok = status == "inconsistent" and rel_map.get("ev-pdf-estimate-amount") == "relevant"
        return ok, "attendu inconsistent avec devis relevant"
    if case_name == "CLM-SYN-004":
        pdf_na = all(
            rel_map.get(k) == "not_applicable"
            for k in rel_map
            if k.startswith("ev-pdf-")
        )
        ok = status == "consistent" and pdf_na
        return ok, "attendu consistent et devis classe not_applicable"
    ok = status == "consistent" and all(v == "relevant" for v in rel_map.values())
    return ok, "attendu consistent sur reformulation collision"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Évaluation en direct de EvidenceAnalysisAgent")
    parser.add_argument("cases", nargs="*", help="Cas à évaluer (défaut : 4 officiels + 3 reformulations)")
    parser.add_argument(
        "--output",
        default="results/milestone-2.1-groq-eval.json",
        help="Chemin du rapport JSON (sans secret)",
    )
    parser.add_argument(
        "--precompute",
        action="store_true",
        help="Pré-exécute les outils indépendants en parallèle avant l'appel LLM",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=4,
        help="Nombre maximal de workers parallèles pour les outils locaux",
    )
    args = parser.parse_args(argv)
    selected = tuple(args.cases) if args.cases else DEFAULT_CASES

    backend = OpenAICompatibleLLMBackend.from_env(
        timeout_seconds=90.0,
        max_rate_limit_retries=4,
    )
    if not backend.api_key.strip() or not backend.model.strip():
        print(
            "Configuration LLM absente. Créez un fichier local '.env' (ignoré par Git) "
            "avec LLM_API_KEY, LLM_BASE_URL et LLM_MODEL avant d'exécuter ce contrôle.",
            flush=True,
        )
        return 1

    print(f"Fournisseur configuré : {backend.base_url} | modèle : {backend.model}", flush=True)
    agent = EvidenceAnalysisAgent(
        backend=backend,
        max_tool_rounds=10,
        max_validation_retries=2,
        max_tool_workers=args.max_workers,
        precompute_independent_tools=args.precompute,
    )

    syn_dir = Path("data/synthetic-dataset")
    claims_path = syn_dir / "claims.json"
    policies_path = syn_dir / "policies.json"
    report_cases: list[dict[str, Any]] = []
    failures = 0

    for case_name in selected:
        try:
            claim, store = _build_case(case_name, claims_path, policies_path)
            baseline = analyze_evidence_consistency(store)
            baseline_status = baseline.evidence_store.consistency.status

            t0 = time.perf_counter()
            result = agent.analyze(claim, store)
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

            rel_map = {r.evidence_id: r.status for r in result.relevance}
            agent_status = result.evidence_store.consistency.status
            semantic_ok, expectation_note = _check_semantic_expectation(case_name, agent_status, rel_map)
            if not semantic_ok:
                failures += 1

            m = result.metrics
            entry = {
                "case": case_name,
                "baseline_status": baseline_status,
                "agent_status": agent_status,
                "matches_baseline": agent_status == baseline_status,
                "semantic_ok": semantic_ok,
                "expectation": expectation_note,
                "incident_category": result.incident_category,
                "relevance": rel_map,
                "findings": [f.model_dump() for f in result.findings],
                "tool_calls_used": result.tool_calls_used,
                "llm_calls": m.llm_calls if m else None,
                "prompt_tokens": m.prompt_tokens if m else None,
                "completion_tokens": m.completion_tokens if m else None,
                "latency_ms": elapsed_ms,
                "http_429_count": m.http_429_count if m else None,
                "rate_limit_retries": m.rate_limit_retries if m else None,
                "validation_retries": m.validation_retries if m else None,
                "tool_calls_total": m.tool_calls_total if m else None,
                "parallel_tool_calls": m.parallel_tool_calls if m else None,
                "cache_hits": m.cache_hits if m else None,
                "tool_execution_ms": m.tool_execution_ms if m else None,
                "context_chars": m.context_chars if m else None,
            }
            report_cases.append(entry)
            print(
                f"[{case_name}] baseline={baseline_status} | agent={agent_status} | "
                f"ok={semantic_ok} | cat={result.incident_category} | "
                f"llm_calls={entry['llm_calls']} | tokens={entry['prompt_tokens']}/{entry['completion_tokens']} | "
                f"429={entry['http_429_count']} | retries={entry['rate_limit_retries']} | "
                f"outils={result.tool_calls_used} | {elapsed_ms:.0f} ms",
                flush=True,
            )
        except Exception as exc:
            failures += 1
            report_cases.append({"case": case_name, "error": str(exc), "semantic_ok": False})
            print(f"[{case_name}] ERREUR : {exc}", flush=True)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(
            {
                "provider_base_url": backend.base_url,
                "model": backend.model,
                "cases": report_cases,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Rapport enregistré dans {output_path}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
