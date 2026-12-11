"""Live local Ollama LLM benchmark comparing qwen3.5:2b and qwen3.5:4b."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import statistics
import time
from pathlib import Path
from typing import Any

import httpx

from backend.config import get_ollama_base_url
from backend.orchestrator import process_claim
from backend.reasoning.blind_arbiter import adjudicate
from backend.reasoning.citation_validator import validate_citations
from backend.reasoning.llm_client import OllamaClient, fetch_ollama_models
from backend.schemas import EvidenceStore

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SYNTHETIC_DIR = _REPO_ROOT / "data" / "synthetic-dataset"
_CLAIMS_PATH = _SYNTHETIC_DIR / "claims.json"
_MODELS = ("qwen3.5:2b", "qwen3.5:4b")
_TARGET_CLAIM_IDS = ("CLM-SYN-001", "CLM-SYN-003")


async def _prepare_stores() -> dict[str, EvidenceStore]:
    claims = json.loads(_CLAIMS_PATH.read_text(encoding="utf-8"))
    by_id = {c["claim_id"]: c for c in claims}
    stores: dict[str, EvidenceStore] = {}
    for cid in _TARGET_CLAIM_IDS:
        store, _ = await process_claim(
            by_id[cid], base_dir=_SYNTHETIC_DIR, offline=True
        )
        assert store is not None
        stores[cid] = store
    return stores


async def _benchmark_single_model(
    model: str,
    stores: dict[str, EvidenceStore],
    base_url: str,
) -> dict[str, Any]:
    timeout = httpx.Timeout(connect=1.5, read=90.0, write=10.0, pool=5.0)
    per_claim: dict[str, Any] = {}
    all_latencies: list[float] = []
    all_citations_ok = True
    sample_letter_001 = ""

    async with httpx.AsyncClient(timeout=timeout) as http_client:
        client = OllamaClient(
            base_url=base_url,
            model=model,
            timeout=timeout,
            client=http_client,
        )

        for cid in _TARGET_CLAIM_IDS:
            store = stores[cid]
            # 1 warmup call (untimed)
            await adjudicate(store, llm_client=client)

            latencies: list[float] = []
            last_res = None
            cit_ok = True
            for _ in range(2):
                t0 = time.perf_counter()
                res = await adjudicate(store, llm_client=client)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                latencies.append(elapsed_ms)
                all_latencies.append(elapsed_ms)
                valid, _ = validate_citations(
                    res.cited_evidence_ids, store, draft_letter=res.draft_letter
                )
                cit_ok = cit_ok and valid
                all_citations_ok = all_citations_ok and valid
                last_res = res

            assert last_res is not None
            if cid == "CLM-SYN-001":
                sample_letter_001 = last_res.draft_letter

            per_claim[cid] = {
                "decision": last_res.decision,
                "letter_source": last_res.letter_source,
                "citation_valid": cit_ok,
                "avg_latency_ms": round(statistics.fmean(latencies), 2),
                "min_latency_ms": round(min(latencies), 2),
                "max_latency_ms": round(max(latencies), 2),
            }

        # Release model from RAM cleanly before benchmarking next model on 8 GB hosts.
        with contextlib.suppress(httpx.RequestError):
            await http_client.post(
                f"{base_url.rstrip('/')}/api/chat",
                json={"model": model, "messages": [], "keep_alive": 0},
                timeout=5.0,
            )

    return {
        "model": model,
        "status": "ok",
        "think": False,
        "avg_latency_ms": round(statistics.fmean(all_latencies), 2),
        "min_latency_ms": round(min(all_latencies), 2),
        "max_latency_ms": round(max(all_latencies), 2),
        "letter_source": per_claim["CLM-SYN-001"]["letter_source"],
        "citation_valid": all_citations_ok,
        "sample_letter": sample_letter_001,
        "per_claim": per_claim,
    }


async def run_llm_benchmark() -> dict[str, Any]:
    """Run comparative timing & citation verification across configured Qwen models."""
    base_url = get_ollama_base_url()
    pulled = fetch_ollama_models(base_url)
    stores = await _prepare_stores()

    results: dict[str, Any] = {}
    for model in _MODELS:
        if pulled is None:
            results[model] = {
                "model": model,
                "status": "unavailable",
                "reason": "Ollama unreachable or offline mode active",
            }
            continue
        if model not in pulled:
            results[model] = {
                "model": model,
                "status": "unavailable",
                "reason": f"Model '{model}' not pulled in local Ollama",
            }
            continue
        results[model] = await _benchmark_single_model(model, stores, base_url)

    return {
        "base_url": base_url,
        "think": False,
        "claims_tested": list(_TARGET_CLAIM_IDS),
        "warmup_runs": 1,
        "timed_runs_per_claim": 2,
        "models": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark local Ollama LLM drafting.")
    parser.add_argument(
        "--output",
        default="results/llm-benchmark.json",
        help="Destination JSON path.",
    )
    args = parser.parse_args(argv)

    report = asyncio.run(run_llm_benchmark())
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
