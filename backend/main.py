"""FastAPI backend for VeriClaim (HackShield 2026 Data & AI Challenge)."""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from evaluate import _render_markdown_report, run_evaluation
from vericlaim.arbiter import validate_citations
from vericlaim.config import Settings, get_settings
from vericlaim.orchestrator import process_claim

CONTRACT_MD = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
SYN_DIR = ROOT / "data" / "synthetic-dataset"
SAMPLE_DIR = ROOT / "data" / "sample-claim"
RESULTS_DIR = ROOT / "results"
REVIEWS_FILE = RESULTS_DIR / "human-reviews.json"

app = FastAPI(
    title="VeriClaim API",
    description="API de tri, analyse multimodale et arbitrage aveugle de sinistres automobiles.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _resolve_settings(offline: bool) -> Settings:
    env_cfg = get_settings()
    if offline:
        return Settings(gemini_api_key="", gemini_model=env_cfg.gemini_model, project_root=ROOT)
    return env_cfg


def _load_prebuilt_cases() -> dict[str, dict[str, Any]]:
    sample = json.loads((SAMPLE_DIR / "claim.json").read_text(encoding="utf-8"))
    claims = json.loads((SYN_DIR / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((SYN_DIR / "policies.json").read_text(encoding="utf-8"))}

    cases: dict[str, dict[str, Any]] = {
        "CLM-DEMO-001": {
            "id": "CLM-DEMO-001",
            "label": "CLM-DEMO-001 — Dossier complet (sample-claim)",
            "tag": "Collision couverte",
            "claim": sample,
            "policy": sample["policy"],
            "base_dir": SAMPLE_DIR,
            "source_name": "sample-claim/claim.json",
        }
    }
    meta = {
        "CLM-SYN-001": ("CLM-SYN-001 — Collision couverte (Automatique)", "Couvert auto"),
        "CLM-SYN-002": ("CLM-SYN-002 — Devis manquant (Revue humaine)", "Piece manquante"),
        "CLM-SYN-003": ("CLM-SYN-003 — Contradictions (Revue fraude)", "Risque fraude"),
        "CLM-SYN-004": ("CLM-SYN-004 — Panne mecanique (Exclusion C-02)", "Non couvert"),
    }
    for claim in claims:
        cid = claim["claim_id"]
        label, tag = meta.get(cid, (cid, "Synthetique"))
        cases[cid] = {
            "id": cid,
            "label": label,
            "tag": tag,
            "claim": claim,
            "policy": policies[claim["policy_id"]],
            "base_dir": SYN_DIR,
            "source_name": "synthetic-dataset/claims.json",
        }
    return cases


class AnalyzeCaseRequest(BaseModel):
    case_id: str
    simulate_missing_file: bool = False
    offline: bool = False


class EvaluateRequest(BaseModel):
    offline: bool = False


class HumanReviewRequest(BaseModel):
    claim_id: str
    action: str
    note: str = ""
    reviewer: str = "Gestionnaire Sinistres"


@app.get("/api/health")
def health() -> dict[str, Any]:
    cfg = get_settings()
    return {
        "status": "ok",
        "has_gemini_key": cfg.has_gemini_key,
        "gemini_model": cfg.gemini_model,
        "default_mode": "gemini" if cfg.has_gemini_key else "fallback_deterministic",
    }


@app.get("/api/cases")
def list_cases() -> list[dict[str, Any]]:
    cases = _load_prebuilt_cases()
    return [
        {
            "id": c["id"],
            "label": c["label"],
            "tag": c["tag"],
            "claim": c["claim"],
            "policy": c["policy"],
        }
        for c in cases.values()
    ]


@app.post("/api/analyze-case")
def analyze_case(payload: AnalyzeCaseRequest) -> dict[str, Any]:
    cases = _load_prebuilt_cases()
    entry = cases.get(payload.case_id)
    if not entry:
        raise HTTPException(status_code=404, detail=f"Case '{payload.case_id}' not found.")

    claim_copy = json.loads(json.dumps(entry["claim"]))
    if payload.simulate_missing_file:
        claim_copy["attachments"] = ["../sample-claim/fichier-manquant-test.txt"]

    decision, store = process_claim(
        claim_data=claim_copy,
        policy_data=entry["policy"],
        base_dir=entry["base_dir"],
        contract_md_path=CONTRACT_MD,
        settings=_resolve_settings(payload.offline),
        source_name=entry["source_name"],
    )
    ok_cits, invalid_cits = validate_citations(decision.citations, store)
    return {
        "decision": decision.model_dump(),
        "evidence_store": store.to_contract_dict(),
        "citations_valid": ok_cits,
        "invalid_citations": invalid_cits,
    }


@app.post("/api/analyze-upload")
async def analyze_upload(
    claim_id: str = Form("CLM-CUSTOM-001"),
    incident_date: str = Form("2026-11-17"),
    incident_type: str = Form("collision"),
    description: str = Form("Choc lateral sur la portiere avant gauche."),
    estimated_amount_eur: float = Form(1850.0),
    coverage: str = Form("collision_damage"),
    deductible_eur: float = Form(300.0),
    offline: bool = Form(False),
    image: UploadFile | None = File(None),
    document: UploadFile | None = File(None),
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        attachments: list[dict[str, str]] = []

        if image is not None and image.filename:
            safe_name = Path(image.filename).name
            (tmp_path / safe_name).write_bytes(await image.read())
            attachments.append({"type": "image", "path": safe_name})

        if document is not None and document.filename:
            safe_name = Path(document.filename).name
            (tmp_path / safe_name).write_bytes(await document.read())
            attachments.append({"type": "pdf", "path": safe_name})

        claim_data = {
            "claim_id": claim_id,
            "incident": {
                "date": incident_date,
                "type": incident_type,
                "description": description,
            },
            "estimated_amount_eur": float(estimated_amount_eur),
            "attachments": attachments,
        }
        policy_data = {
            "policy_id": "POL-CUSTOM-001",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "coverage": [coverage],
            "deductible_eur": float(deductible_eur),
        }

        decision, store = process_claim(
            claim_data=claim_data,
            policy_data=policy_data,
            base_dir=tmp_path,
            contract_md_path=CONTRACT_MD,
            settings=_resolve_settings(offline),
            source_name="custom-upload",
        )
        ok_cits, invalid_cits = validate_citations(decision.citations, store)
        return {
            "decision": decision.model_dump(),
            "evidence_store": store.to_contract_dict(),
            "citations_valid": ok_cits,
            "invalid_citations": invalid_cits,
        }


@app.post("/api/evaluate")
def evaluate_endpoint(payload: EvaluateRequest) -> dict[str, Any]:
    metrics = run_evaluation(offline=payload.offline)
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "evaluation-metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (RESULTS_DIR / "evaluation-report.md").write_text(
        _render_markdown_report(metrics), encoding="utf-8"
    )
    return metrics


@app.get("/api/human-reviews")
def list_human_reviews() -> list[dict[str, Any]]:
    if not REVIEWS_FILE.exists():
        return []
    return json.loads(REVIEWS_FILE.read_text(encoding="utf-8"))


@app.post("/api/human-review")
def submit_human_review(payload: HumanReviewRequest) -> dict[str, Any]:
    RESULTS_DIR.mkdir(exist_ok=True)
    reviews = list_human_reviews()
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "claim_id": payload.claim_id,
        "action": payload.action,
        "note": payload.note,
        "reviewer": payload.reviewer,
    }
    reviews.insert(0, record)
    REVIEWS_FILE.write_text(json.dumps(reviews, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"status": "saved", "record": record}
