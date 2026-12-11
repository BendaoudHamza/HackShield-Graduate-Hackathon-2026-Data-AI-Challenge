"""Exercise the optional live model and record accepted and rejected output."""
import asyncio
import json
import os
from unittest.mock import patch

import httpx

from backend.app import llm
from backend.app.main import app
from backend.app.policy_repository import DATA, ROOT, SYNTHETIC

EXAMPLES = {
    "standard": (DATA / "sample-claim/repair-estimate.txt").read_text(),
    "unfamiliar_english": "Customer payable | 1850 EUR\nPrepared | 2026-11-18",
    "unfamiliar_french": "Net client | 1 850,00 EUR\nÉtabli le | 18/11/2026",
    "no_price": "Prepared | 2026-11-18\nPrice is pending.",
    "subtotal_only": "Subtotal | 1850 EUR\nPrepared | 2026-11-18",
}


async def main():
    model = os.environ["VERICLAIM_OLLAMA_MODEL"]
    claim = json.loads((SYNTHETIC / "claims.json").read_text())[0]
    records = []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for name, text in EXAMPLES.items():
            requests = []

            def bookkeep(prompt, data, schema):
                answer = provider_ask(prompt, data, schema)
                requests.append({"stage": "extraction" if "fields" in data else "policy", "output": answer})
                return answer

            with patch("backend.app.llm.ask", side_effect=bookkeep), patch(
                "backend.app.policy_rag.ask", side_effect=bookkeep
            ):
                response = await client.post("/api/v1/claims/analyze", files=[
                    ("claim", (None, json.dumps(claim))), ("files", ("quote.txt", text)),
                ])
            response.raise_for_status()
            result = response.json()
            recovered = {
                item["evidence_id"]: item["attributes"]["value"]
                for item in result["evidence_store"]["evidences"]
                if item["attributes"].get("method") == "ollama"
            }
            expected = "COVERED" if name == "standard" else "HUMAN_REVIEW"
            assert result["decision"] == expected
            if name in ("no_price", "subtotal_only"):
                assert "ev-estimate-total" not in recovered
            records.append({
                "case": name, "decision": result["decision"], "recovered": recovered,
                "verified_excerpt": bool(result.get("generated_explanation")), "requests": requests,
            })
            print(name, result["decision"], recovered, flush=True)
    (ROOT / "results/qwen-evaluation.json").write_text(
        json.dumps({"model": model, "cases": records}, ensure_ascii=False, indent=2) + "\n"
    )


provider_ask = llm.ask

if __name__ == "__main__":
    asyncio.run(main())
