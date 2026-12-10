"""Fake pipeline for testing the metrics code only: echoes expected results with 3 injected mistakes per split."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path

# claim_id -> injected mistake (3 per split)
MISTAKES = {
    "CLM-TST-001": "wrong_route", "CLM-TST-009": "invented_citation", "CLM-TST-014": "fraud_false_positive",
    "CLM-SYN-001": "wrong_route", "CLM-SYN-003": "invented_citation", "CLM-SYN-004": "fraud_false_positive",
}
SCORES = {"low": 0.1, "unknown": 0.3, "high": 0.85}  # fraud_risk -> fraud_score


@dataclass
class FakeResult:
    decision: dict
    evidence_store: dict
    status: str
    errors: list[str] = field(default_factory=list)


async def process_claim(claim: dict, policy: dict, base_dir: Path) -> FakeResult:
    cid = claim["claim_id"]
    exp = next(e for e in json.loads((base_dir / "expected-results.json").read_text()) if e["claim_id"] == cid)
    await asyncio.sleep((5 + sum(map(ord, cid)) % 26) / 1000)  # deterministic 5-30 ms
    mistake = MISTAKES.get(cid)

    route = exp["route"]
    if mistake == "wrong_route":
        route = "human_review" if route == "automatic" else "automatic"
    score, signals = SCORES[exp["fraud_risk"]], []
    if exp["fraud_risk"] == "high" or mistake == "fraud_false_positive":
        score, signals = 0.85, ["Synthetic fraud signal from the fake pipeline."]
    citations = ["ev-form-incident-date", *exp["required_citations"]]
    if mistake == "invented_citation":
        citations.append("ev-invented")

    store = {"claim_id": cid, "domain": "auto",
             "evidences": [{"evidence_id": "ev-form-incident-date", "source_type": "form",
                            "source_ref": "claims.json#/incident/date", "confidence": 1.0,
                            "claim": f"Declared incident date is {claim['incident']['date']}."}],
             "fraud": {"score": score, "signals": signals},
             "consistency": {"status": "consistent", "issues": []}}
    decision = {"claim_id": cid, "decision": exp["coverage_decision"], "route": route, "fraud_score": score,
                "fraud_signals": signals, "eligible_amount_eur": exp.get("expected_eligible_amount_eur"),
                "citations": citations, "confidence": 0.9, "needs_human_review": route != "automatic",
                "explanation": "Fake pipeline output."}
    return FakeResult(decision, store, "needs_human_review" if route != "automatic" else "ok")
