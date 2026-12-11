"""Empirical bilingual (FR + EN) contract RAG benchmark across lexical BM25 and Ollama embeddings."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from backend.agents.contract_rag import (
    _DEFAULT_CONTRACT_PATH,
    _fetch_embedding_scores,
    parse_contract_clauses,
    retrieve_clauses,
)
from backend.config import get_ollama_base_url, is_offline_mode
from backend.reasoning.llm_client import fetch_ollama_models

_REPO_ROOT = Path(__file__).resolve().parent.parent
_EMBED_MODELS = ("embeddinggemma-2:270m", "nomic-embed-text:latest")


@dataclass(frozen=True)
class RagBenchmarkQuery:
    query_id: str
    lang: str
    query: str
    expected_clause_id: str


BENCHMARK_QUERIES: list[RagBenchmarkQuery] = [
    RagBenchmarkQuery(
        "RAG-01",
        "en",
        "collision damage covered within policy effective dates and consistent event",
        "C-01",
    ),
    RagBenchmarkQuery(
        "RAG-02",
        "fr",
        "dommages collision couverts pendant la periode de validite du contrat",
        "C-01",
    ),
    RagBenchmarkQuery(
        "RAG-03",
        "en",
        "engine mechanical failure without collision excluded from coverage",
        "C-02",
    ),
    RagBenchmarkQuery(
        "RAG-04",
        "fr",
        "panne mecanique moteur sans accident exclue de la garantie collision",
        "C-02",
    ),
    RagBenchmarkQuery(
        "RAG-05",
        "en",
        "missing repair estimate or insufficient evidence requires human review",
        "C-03",
    ),
    RagBenchmarkQuery(
        "RAG-06",
        "fr",
        "devis manquant ou preuve insuffisante necessite une revue humaine sans prouver fraude",
        "C-03",
    ),
    RagBenchmarkQuery(
        "RAG-07",
        "en",
        "material contradictions between repair estimate amount and incident date require fraud review",
        "C-04",
    ),
    RagBenchmarkQuery(
        "RAG-08",
        "fr",
        "contradictions entre date du sinistre description et devis exigent revue fraude",
        "C-04",
    ),
    RagBenchmarkQuery(
        "RAG-09",
        "en",
        "policy deductible subtracted from accepted eligible repair payout amount",
        "C-05",
    ),
    RagBenchmarkQuery(
        "RAG-10",
        "fr",
        "franchise deduite du montant eligible de reparation apres acceptation",
        "C-05",
    ),
    RagBenchmarkQuery(
        "RAG-11",
        "en",
        "transmission breakdown with no road impact claim denial",
        "C-02",
    ),
    RagBenchmarkQuery(
        "RAG-12",
        "fr",
        "signalement de fraude ne constitue pas une preuve automatique sans verification",
        "C-04",
    ),
]


def _resolve_contract_path() -> Path:
    alt_dir = _REPO_ROOT / "data" / "contracts"
    if alt_dir.is_dir():
        candidates = sorted(alt_dir.glob("*.md"))
        if candidates:
            return candidates[0]
    return _DEFAULT_CONTRACT_PATH


def _score_metrics(ranked_lists: list[list[str]], expected_ids: list[str], latencies: list[float]) -> dict[str, Any]:
    n = len(ranked_lists)
    r1 = sum(
        exp in preds[:1] for preds, exp in zip(ranked_lists, expected_ids, strict=True)
    ) / n
    r2 = sum(
        exp in preds[:2] for preds, exp in zip(ranked_lists, expected_ids, strict=True)
    ) / n
    r3 = sum(
        exp in preds[:3] for preds, exp in zip(ranked_lists, expected_ids, strict=True)
    ) / n
    rr_sum = 0.0
    for preds, exp in zip(ranked_lists, expected_ids, strict=True):
        if exp in preds:
            rr_sum += 1.0 / (preds.index(exp) + 1)
    mrr = rr_sum / n
    return {
        "status": "ok",
        "n_queries": n,
        "recall_at_1": round(r1, 4),
        "recall_at_2": round(r2, 4),
        "recall_at_3": round(r3, 4),
        "mrr": round(mrr, 4),
        "avg_latency_ms": round(statistics.fmean(latencies), 3),
    }


async def _benchmark_lexical_bm25(contract_path: Path) -> dict[str, Any]:
    ranked_lists: list[list[str]] = []
    latencies: list[float] = []
    per_query: list[dict[str, Any]] = []

    for item in BENCHMARK_QUERIES:
        t0 = time.perf_counter()
        results = await retrieve_clauses(
            item.query_id,
            item.query,
            top_k=5,
            contract_path=contract_path,
            offline=True,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        ranked = [str(ev.attributes.get("clause_id", "")).upper() for ev in results]
        ranked_lists.append(ranked)
        latencies.append(elapsed_ms)
        per_query.append(
            {
                "query_id": item.query_id,
                "lang": item.lang,
                "expected": item.expected_clause_id,
                "top3": ranked[:3],
                "hit_at_1": ranked[:1] == [item.expected_clause_id],
                "latency_ms": round(elapsed_ms, 3),
            }
        )

    metrics = _score_metrics(
        ranked_lists, [q.expected_clause_id for q in BENCHMARK_QUERIES], latencies
    )
    metrics["per_query"] = per_query
    return metrics


async def _benchmark_ollama_dense(
    contract_path: Path,
    model: str,
    *,
    base_url: str,
) -> dict[str, Any]:
    if is_offline_mode():
        return {"model": model, "status": "unavailable", "reason": "VERICLAIM_OFFLINE=1"}

    clauses = tuple(parse_contract_clauses(contract_path))
    if not clauses:
        return {"model": model, "status": "unavailable", "reason": "No contract clauses parsed"}

    pulled = fetch_ollama_models(base_url)
    if pulled is None:
        return {"model": model, "status": "unavailable", "reason": f"Ollama unreachable at {base_url}"}
    if model not in pulled and model.split(":")[0] not in {p.split(":")[0] for p in pulled}:
        return {"model": model, "status": "unavailable", "reason": f"Model '{model}' not pulled in local Ollama"}

    timeout = httpx.Timeout(connect=1.5, read=30.0, write=10.0, pool=5.0)
    ranked_lists: list[list[str]] = []
    latencies: list[float] = []

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            for item in BENCHMARK_QUERIES:
                t0 = time.perf_counter()
                scores = await _fetch_embedding_scores(
                    clauses,
                    item.query,
                    base_url=base_url,
                    embed_model=model,
                    timeout=timeout,
                    client=client,
                    contract_path=str(contract_path),
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if scores is None:
                    return {
                        "model": model,
                        "status": "unavailable",
                        "reason": f"Embedding request failed or invalid for '{model}'",
                    }
                idx_order = np.argsort(-scores, kind="stable")
                ranked_lists.append([clauses[int(i)].clause_id for i in idx_order])
                latencies.append(elapsed_ms)
    except httpx.RequestError as exc:
        return {"model": model, "status": "unavailable", "reason": str(exc)}

    metrics = _score_metrics(
        ranked_lists, [q.expected_clause_id for q in BENCHMARK_QUERIES], latencies
    )
    metrics["model"] = model
    return metrics


async def run_rag_benchmark(
    *,
    contract_path: Path | None = None,
    offline: bool = False,
) -> dict[str, Any]:
    """Run bilingual RAG comparison across BM25 and optional Ollama dense embedders."""
    resolved_contract = (contract_path or _resolve_contract_path()).resolve()
    base_url = get_ollama_base_url()

    bm25_res = await _benchmark_lexical_bm25(resolved_contract)
    dense_results: dict[str, Any] = {}
    for model_name in _EMBED_MODELS:
        if offline:
            dense_results[model_name] = {
                "model": model_name,
                "status": "unavailable",
                "reason": "Skipped in explicit offline mode",
            }
        else:
            dense_results[model_name] = await _benchmark_ollama_dense(
                resolved_contract, model_name, base_url=base_url
            )

    return {
        "contract_path": resolved_contract.relative_to(_REPO_ROOT).as_posix(),
        "n_queries": len(BENCHMARK_QUERIES),
        "languages": sorted({q.lang for q in BENCHMARK_QUERIES}),
        "retrievers": {
            "lexical_bm25": bm25_res,
            **dense_results,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark contract clause retrieval (BM25 vs Ollama embeddings)."
    )
    parser.add_argument(
        "--output",
        default="results/rag-benchmark.json",
        help="Output JSON path.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Skip live Ollama checks and benchmark offline BM25 only.",
    )
    args = parser.parse_args(argv)

    report = asyncio.run(run_rag_benchmark(offline=args.offline))
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    summary = {
        name: {
            k: v
            for k, v in data.items()
            if k != "per_query"
        }
        for name, data in report["retrievers"].items()
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
