"""Small deterministic evaluation used by the API health dashboard."""

from __future__ import annotations

import json
import math
from pathlib import Path
from time import perf_counter

from backend.orchestration.graph import execute_claim_graph


DATA = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


async def evaluate_official_cases() -> dict[str, object]:
    claims = json.loads((DATA / "claims.json").read_text(encoding="utf-8"))
    policies = {item["policy_id"]: item for item in json.loads((DATA / "policies.json").read_text(encoding="utf-8"))}
    expected = {item["claim_id"]: item for item in json.loads((DATA / "expected-results.json").read_text(encoding="utf-8"))}
    decision_hits = route_hits = citation_hits = abstentions = 0
    latencies: list[float] = []
    for claim in claims:
        started = perf_counter()
        state = await execute_claim_graph(claim, policies[claim["policy_id"]])
        latencies.append((perf_counter() - started) * 1000)
        decision = state["decision"]
        label = expected[claim["claim_id"]]
        decision_hits += decision.decision.value == label["coverage_decision"]
        route_hits += decision.route.value == label["route"]
        citation_hits += set(label["required_citations"]) <= set(decision.citations) and state["citation_validation"].valid
        abstentions += decision.decision.value == "undetermined"
    size = len(claims)
    ordered = sorted(latencies)
    p95 = ordered[max(0, math.ceil(0.95 * size) - 1)] if ordered else None
    return {
        "sample_size": size,
        "decision_accuracy": decision_hits / size if size else None,
        "routing_accuracy": route_hits / size if size else None,
        "citation_validity_rate": citation_hits / size if size else None,
        "abstention_rate": abstentions / size if size else None,
        "latency_mean_ms": sum(latencies) / size if size else None,
        "latency_p95_ms": p95,
        "source": "official-axa-synthetic-cases-runtime",
    }
