"""Run from the repository root: python -m results.benchmark."""
import argparse
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx

from backend.main import CLAUSES, DATA, app

RATES = {"gemini": [0.30, 2.50], "groq": [0.17, 0.36]}
SOURCE = DATA / "synthetic-dataset"
DEMO = DATA / "upload-demo"
AsyncClient = httpx.AsyncClient


def cases():
    claim_forms = json.loads((SOURCE / "claims.json").read_text())
    references = json.loads((SOURCE / "expected-results.json").read_text())
    estimate = (DEMO / "repair-estimate.txt").read_bytes()
    for index, (claim, reference) in enumerate(zip(claim_forms, references)):
        yield claim["claim_id"], claim, None if index == 1 else estimate, [], reference, 200
    base = claim_forms[0]
    review = dict(coverage_decision="undetermined", route="human_review", fraud_risk="unknown", required_citations=["C-03"])
    images = [(path.name, path.read_bytes()) for path in sorted(DEMO.glob("*.png"))]
    yield "two-photos", json.loads((DEMO / "claim.json").read_text()), estimate, images, references[0], 200
    yield "corrupt-photo", base, estimate, [("broken.png", b"invalid PNG")], review, 200
    yield "missing-estimate", base, None, [], review, 200
    yield "invalid-form", dict(base, incident={"date": "invalid"}), estimate, [], {}, 422
    benign = dict(base, estimated_amount_eur=3000)
    benign["incident"] = dict(base["incident"], description="Lateral collision. Initial EUR 3000 estimate was revised after inspection.")
    yield "benign-revision", benign, estimate, [], review, 200


async def run(repeats):
    runs = []
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://benchmark.local") as client:
        for repeat in range(1, repeats + 1):
            for name, claim, estimate, photos, expected, status in cases():
                calls = []

                async def usage(response):
                    provider = "gemini" if response.request.url.host == "generativelanguage.googleapis.com" else "groq"
                    call = {"provider": provider, "status": response.status_code, "input": None, "output": None}
                    if response.is_success:
                        await response.aread()
                        data = response.json()
                        if provider == "gemini":
                            tokens = data.get("usageMetadata", {})
                            call["input"] = tokens.get("promptTokenCount")
                            if tokens.get("candidatesTokenCount") is not None:
                                call["output"] = tokens["candidatesTokenCount"] + tokens.get("thoughtsTokenCount", 0)
                        else:
                            tokens = data.get("usage", {})
                            call["input"] = tokens.get("prompt_tokens")
                            call["output"] = tokens.get("completion_tokens")
                    if call["input"] is not None and call["output"] is not None:
                        call["cost_usd"] = sum(a * b for a, b in zip(RATES[provider], (call["input"], call["output"]))) / 1_000_000
                    calls.append(call)

                def provider_client(**kwargs):
                    return AsyncClient(event_hooks={"response": [usage]}, **kwargs)

                files = [("claim_file", ("claim.json", json.dumps(claim), "application/json"))]
                if estimate is not None:
                    files.append(("estimate", ("estimate.txt", estimate, "text/plain")))
                for filename, content in photos:
                    files.append(("photos", (filename, content, "image/png")))
                start = perf_counter()
                with patch("backend.main.httpx.AsyncClient", side_effect=provider_client):
                    response = await client.post("/api/claims/analyze", files=files)
                elapsed = perf_counter() - start
                payload = response.json()
                result = payload.get("result", {})
                store = payload.get("evidence_store", {})
                keys = ("coverage_decision", "route", "fraud_risk", "required_citations")
                expected = {key: expected[key] for key in keys if key in expected}
                observed = {key: result[key] for key in keys if key in result}
                evidence = store.get("evidences", [])
                runs.append({
                    "case": name, "repeat": repeat, "http_status": response.status_code,
                    "expected_status": status, "seconds": elapsed, "expected": expected,
                    "observed": observed, "eligible_eur": result.get("eligible_amount_eur"),
                    "fraud_score": store.get("fraud", {}).get("score"),
                    "issues": store.get("consistency", {}).get("issues", []),
                    "photo_evidence_count": sum(item["source_type"] == "image" for item in evidence),
                    "policy_note_present": bool(result.get("policy_note")),
                    "citations_valid": bool(result) and set(result["required_citations"]) <= CLAUSES.keys()
                        and set(result["evidence_citations"]) <= {item["evidence_id"] for item in evidence},
                    "matched": status == response.status_code and expected == observed,
                    "provider_calls": calls,
                    "cost_usd": sum(call.get("cost_usd", 0) for call in calls),
                })
                print(repeat, name, observed.get("route", response.status_code), round(elapsed, 3), flush=True)
    return runs


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if not all(os.getenv(key) for key in ["GEMINI_API_KEY", "GROQ_API_KEY"]):
        parser.error("Live benchmarking requires both provider keys in the environment.")
    models = {"gemini": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
              "groq": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")}
    if models != {"gemini": "gemini-3.5-flash-lite", "groq": "openai/gpt-oss-20b"}:
        parser.error("Configured models do not match the verified pricing table.")
    raw = {"run_at": datetime.now(ZoneInfo("Africa/Casablanca")).isoformat(timespec="seconds"),
           "models": models, "usd_per_million": RATES, "runs": asyncio.run(run(args.repeats))}
    Path("results/legacy-provider-evaluation.json").write_text(json.dumps(raw, indent=2) + "\n")
