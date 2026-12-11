"""Run the key-free synthetic evaluation from the repository root."""
import asyncio
import json
from statistics import median

import httpx
from jsonschema import validate

from backend.app.main import app
from backend.app.policy_repository import DATA, ROOT, SYNTHETIC


async def main():
    claims = json.loads((SYNTHETIC / "claims.json").read_text())
    expected = json.loads((SYNTHETIC / "expected-results.json").read_text())
    estimate = (DATA / "sample-claim/repair-estimate.txt").read_bytes()
    schema = json.loads((ROOT / "contracts/evidence-store.schema.json").read_text())
    rows, citation_count = [], 0
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://eval") as client:
        for index, (claim, answer) in enumerate(zip(claims, expected)):
            fields = [("claim", (None, json.dumps(claim)))]
            if index != 1:
                fields.append(("files", ("repair-estimate.txt", estimate)))
            response = await client.post("/api/v1/claims/analyze", files=fields)
            response.raise_for_status()
            result = response.json()
            score = result["fraud_risk_score"]
            risk = "unknown" if score is None else "high" if score >= .5 else "low"
            decision = {"covered": "COVERED", "not_covered": "NOT_COVERED", "undetermined": "HUMAN_REVIEW"}
            match = (result["decision"] == decision[answer["coverage_decision"]]
                     and result["route"] == answer["route"] and risk == answer["fraud_risk"]
                     and [clause["clause_id"] for clause in result["matched_clauses"]] == answer["required_citations"])
            validate(result["evidence_store"], schema)
            available = {e["evidence_id"] for e in result["evidence_store"]["evidences"]}
            assert set(result["citations"]) <= available
            citation_count += len(result["citations"])
            rows.append({key: result[key] for key in ("claim_id", "decision", "route",
                         "eligible_amount_eur", "processing_time_ms", "fraud_risk_score")} | {"matched": match})
            if index == 0:
                (ROOT / "results/example-decision.json").write_text(json.dumps(result, indent=2) + "\n")
    summary = {"squad": "CW9", "cases": rows, "exact_matches": sum(r["matched"] for r in rows),
               "review_count": sum(r["route"] != "automatic" for r in rows), "resolvable_citations": citation_count,
               "median_backend_ms": median(r["processing_time_ms"] for r in rows), "provider_cost_usd": 0}
    (ROOT / "results/evaluation.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    if not all(row["matched"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    import os
    os.environ.pop("VERICLAIM_OLLAMA_MODEL", None)
    asyncio.run(main())
