"""FastAPI service and interactive review portal for VeriClaim."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from vericlaim.config import Settings
from vericlaim.orchestrator import ClaimOrchestrator, load_synthetic_cases
from vericlaim.schemas import ClaimInput, DecisionResult, PolicyInput

settings = Settings.from_env()
orchestrator = ClaimOrchestrator(settings=settings)
app = FastAPI(
    title="VeriClaim — Multimodal Auto Claims Verification (Team blackrock)",
    version="0.1.0",
)

# In-memory claim store seeded cleanly on demand
_DECISIONS: dict[str, DecisionResult] = {}


class ProcessClaimRequest(BaseModel):
    claim: ClaimInput
    policy: PolicyInput | None = None


class HumanResolutionRequest(BaseModel):
    reviewer: str
    final_decision: str
    notes: str = ""


@app.get("/", response_class=HTMLResponse)
def serve_portal() -> HTMLResponse:
    static_path = Path(__file__).parent / "static" / "index.html"
    if not static_path.is_file():
        return HTMLResponse("<h1>VeriClaim API Running</h1>", status_code=200)
    return HTMLResponse(static_path.read_text(encoding="utf-8"), status_code=200)


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "team": "blackrock",
        "llm_mode": settings.llm_mode,
        "vehide_model_ready": settings.vehide_model_path.is_file(),
    }


@app.get("/cases/synthetic")
def list_synthetic_cases() -> list[dict[str, Any]]:
    cases = load_synthetic_cases(settings.repo_root)
    return [
        {
            "claim": c.model_dump(mode="json"),
            "policy": p.model_dump(mode="json") if p else None,
        }
        for c, p in cases
    ]


@app.post("/cases/run-synthetic")
async def run_all_synthetic_cases() -> list[dict[str, Any]]:
    cases = load_synthetic_cases(settings.repo_root)
    outputs = []
    for claim, pol in cases:
        res = await orchestrator.process_claim(claim, pol)
        _DECISIONS[res.claim_id] = res
        outputs.append(res.model_dump(mode="json"))
    return outputs


@app.post("/claims/process")
async def process_claim_endpoint(req: ProcessClaimRequest) -> dict[str, Any]:
    res = await orchestrator.process_claim(req.claim, req.policy)
    _DECISIONS[res.claim_id] = res
    return res.model_dump(mode="json")


@app.get("/claims/{claim_id}")
def get_claim(claim_id: str) -> dict[str, Any]:
    if claim_id not in _DECISIONS:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_id}' not found.")
    return _DECISIONS[claim_id].model_dump(mode="json")


@app.get("/review-queue")
def get_review_queue() -> list[dict[str, Any]]:
    queue = [
        d.model_dump(mode="json")
        for d in _DECISIONS.values()
        if d.needs_human_review and d.human_resolution is None
    ]
    return queue


@app.post("/review/{claim_id}/resolve")
def resolve_review(claim_id: str, req: HumanResolutionRequest) -> dict[str, Any]:
    if claim_id not in _DECISIONS:
        raise HTTPException(status_code=404, detail=f"Claim '{claim_id}' not found.")
    dec = _DECISIONS[claim_id]
    dec.human_resolution = {
        "reviewer": req.reviewer,
        "final_decision": req.final_decision,
        "notes": req.notes,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
    }
    dec.needs_human_review = False
    return dec.model_dump(mode="json")


@app.get("/metrics")
def get_metrics() -> dict[str, Any]:
    results: dict[str, Any] = {}
    for key, filename in (
        ("benchmark", "benchmark-metrics.json"),
        ("vehide", "vehide-eval.json"),
        ("perturbations", "perturbation-results.json"),
        ("synthetic", "synthetic-results.json"),
    ):
        p = settings.results_dir / filename
        if p.is_file():
            results[key] = json.loads(p.read_text(encoding="utf-8"))
    results["processed_in_session"] = len(_DECISIONS)
    return results
