"""Run the synthetic retrieval benchmark against a local ClaimShield service."""

import argparse
import os
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

import httpx

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "data/synthetic-dataset"
QUERIES = {"C-01": "collision damage policy effective dates", "C-02": "mechanical failure exclusion",
           "C-03": "missing evidence requirement", "C-04": "fraud review contradictions history",
           "C-05": "deductible eligible repair amount"}


def benchmark(url):
    with httpx.Client(headers={"Authorization":"Bearer "+os.environ["CLAIMSHIELD_EVAL_TOKEN"]},base_url=url, timeout=120) as client:
        schedule = json.loads((PACK / "policies.json").read_text())[0]
        contract = PACK / "contracts/auto-policy-synthetic.md"
        start = perf_counter()
        indexed = client.post("/api/v1/policies", data={"schedule": json.dumps(schedule)},
                              files={"contract": (contract.name, contract.read_bytes(), "text/markdown")})
        index_result = indexed.raise_for_status().json()
        index_ms = 1000 * (perf_counter() - start)
        body = json.loads((ROOT / "fixtures/policy-collision.json").read_text())
        client.post("/v1/evidence-stores", json=body).raise_for_status()
        base = "/api/v1/claims/" + body["claim_id"]
        ranks, latencies, modes = [], [], []
        calls = index_result["embedding_calls"]
        for expected, query in QUERIES.items():
            start = perf_counter()
            report = client.get(base + "/clauses", params={"query": query, "k": 1}).raise_for_status().json()
            latencies.append(1000 * (perf_counter() - start))
            ranks.append(report["clauses"][0]["clause_id"] == expected)
            modes.append(report["mode"])
            calls += report["embedding_calls"]
        start = perf_counter()
        coverage = client.get(base + "/coverage").raise_for_status().json()
        return {"indexed": index_result, "index_ms": round(index_ms, 1), "query_modes": modes,
                "top1_correct": sum(ranks), "queries": len(ranks), "mean_query_ms": round(mean(latencies), 1),
                "p95_query_ms": round(max(latencies), 1), "coverage": coverage["assessment"]["decision"],
                "eligible_eur": coverage["assessment"]["calculation"]["eligible_amount_eur"],
                "coverage_ms": round((perf_counter() - start) * 1000, 1),
                "embedding_calls": calls + coverage["embedding_calls"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    print(json.dumps(benchmark(parser.parse_args().url), indent=2))
