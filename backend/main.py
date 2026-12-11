"""FastAPI backend for VeriClaim (HackShield 2026 Data & AI Challenge)."""

from __future__ import annotations

import json
import uuid
import sqlite3
from contextlib import closing
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from evaluate import run_evaluation, write_reports
from vericlaim.arbiter import validate_citations
from vericlaim.comparison import declared_vs_extracted
from vericlaim.config import Settings, get_settings
from vericlaim.orchestrator import process_claim

CONTRACT_MD = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
SYN_DIR = ROOT / "data" / "synthetic-dataset"
SAMPLE_DIR = ROOT / "data" / "sample-claim"
RESULTS_DIR = ROOT / "results"
QUEUE_FILE = RESULTS_DIR / "review-queue.sqlite3"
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
        return Settings(gemini_api_key="", gemini_model=env_cfg.gemini_model, project_root=ROOT, offline=True)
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
    revision: str | None = None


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
    return analysis_response(decision, store, claim_copy, case_id=payload.case_id)


PREVIEW_MEDIA_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
                       ".jpeg": "image/jpeg", ".webp": "image/webp"}


@app.get("/api/case-attachment/{case_id}/{filename}")
def case_attachment(case_id: str, filename: str) -> FileResponse:
    """Serve an image preview for a prebuilt demo case. Only files listed in that case are served."""
    entry = _load_prebuilt_cases().get(case_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Case not found.")
    data_root = (ROOT / "data").resolve()
    for item in entry["claim"].get("attachments", []):
        rel = item.get("path", "") if isinstance(item, dict) else str(item)
        if Path(rel).name != filename:
            continue
        path = (entry["base_dir"] / rel).resolve()
        media_type = PREVIEW_MEDIA_TYPES.get(path.suffix.lower())
        if media_type and path.is_relative_to(data_root) and path.is_file():
            return FileResponse(path, media_type=media_type,
                                headers={"Content-Security-Policy": "script-src 'none'"})
    raise HTTPException(status_code=404, detail="Attachment not available for preview.")


@app.post("/api/analyze-upload")
async def analyze_upload(
    claim_id: str = Form(...),
    incident_date: str = Form(...),
    incident_type: str = Form(...),
    description: str = Form(...),
    estimated_amount_eur: float | None = Form(None),
    coverage: str = Form(...),
    deductible_eur: float = Form(...),
    offline: bool = Form(False),
    image: UploadFile | None = File(None),
    document: UploadFile | None = File(None),
    audio: UploadFile | None = File(None),
    require_image: bool = Form(False),
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        attachments: list[dict[str, str]] = []
        uploads: list[dict[str, str]] = []

        # Only files actually sent are attached. A missing photo is never replaced by a sample image;
        # the pipeline records it explicitly as `ev-missing-image`.
        allowed_suffixes = {
            ".svg", ".jpg", ".png", ".jpeg", ".webp", ".pdf", ".txt",
            ".wav", ".mp3", ".m4a", ".ogg", ".vtt", ".srt",
        }
        for kind, upload in (("image", image), ("pdf", document), ("audio", audio)):
            if upload and upload.filename:
                # Use separate generated basenames even if multiple uploaded files share a name.
                suffix = Path(upload.filename).suffix.lower()
                safe_name = kind + (suffix if suffix in allowed_suffixes else ".unknown")
                content = await upload.read()
                if not content:
                    continue  # An empty file field is treated as "not provided".
                (tmp_path / safe_name).write_bytes(content)
                attachments.append({"type": kind, "path": safe_name})
                uploads.append({"kind": kind, "stored_as": safe_name,
                                "original_name": Path(upload.filename).name[:120]})

        claim_data = {
            "claim_id": claim_id,
            "incident": {
                "date": incident_date,
                "type": incident_type,
                "description": description,
            },
            "estimated_amount_eur": estimated_amount_eur,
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
            require_image=require_image,
        )
        return analysis_response(decision, store, claim_data, uploads=uploads)


@app.post("/api/evaluate")
def evaluate_endpoint(payload: EvaluateRequest) -> dict[str, Any]:
    metrics = run_evaluation(offline=payload.offline)
    write_reports(metrics, RESULTS_DIR, ROOT / "reports")
    return metrics


def queue_connection():
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(QUEUE_FILE)
    connection.execute("""CREATE TABLE IF NOT EXISTS review_queue (
        claim_id TEXT PRIMARY KEY, payload TEXT NOT NULL
    )""")
    connection.execute("CREATE TABLE IF NOT EXISTS review_history (payload TEXT NOT NULL)")
    return connection


def analysis_response(decision, store, claim=None, *, case_id=None, uploads=None):
    valid, invalid = validate_citations(decision.citations, store)
    claim = claim or {}
    response = {
        "revision": uuid.uuid4().hex,
        "inputs": {"incident": claim.get("incident"), "attachments": [
            Path(a.get("path", "") if isinstance(a, dict) else a).name for a in claim.get("attachments", [])
        ], "estimated_amount_eur": claim.get("estimated_amount_eur"), "case_id": case_id,
            "uploads": uploads or []},
        "comparison": declared_vs_extracted(store),
        "decision": decision.model_dump(),
        "evidence_store": store.to_contract_dict(),
        "classification": store.classification.model_dump() if store.classification else None,
        "citations_valid": valid,
        "invalid_citations": invalid,
    }
    with closing(queue_connection()) as connection, connection:
        if decision.needs_human_review:
            connection.execute("INSERT OR REPLACE INTO review_queue VALUES (?, ?)",
                               (decision.claim_id, json.dumps(response)))
        else:
            connection.execute("DELETE FROM review_queue WHERE claim_id=?", (decision.claim_id,))
    return response


@app.get("/api/review-queue")
def review_queue():
    with closing(queue_connection()) as connection:
        rows = connection.execute("SELECT payload FROM review_queue ORDER BY rowid").fetchall()
    return [json.loads(row[0]) for row in rows]


@app.get("/api/human-reviews")
def list_human_reviews() -> list[dict[str, Any]]:
    legacy = json.loads(REVIEWS_FILE.read_text(encoding="utf-8")) if REVIEWS_FILE.exists() else []
    with closing(queue_connection()) as connection:
        rows = connection.execute("SELECT payload FROM review_history ORDER BY rowid DESC").fetchall()
    return [json.loads(row[0]) for row in rows] + legacy


@app.post("/api/human-review")
def submit_human_review(payload: HumanReviewRequest) -> dict[str, Any]:
    if payload.action in {"approve", "deny"} and not payload.note.strip():
        raise HTTPException(status_code=422, detail="Motif de la decision requis.")
    record = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), **payload.model_dump()}
    with closing(queue_connection()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT payload FROM review_queue WHERE claim_id=?", (payload.claim_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=409, detail="Dossier deja traite ou absent de la file.")
        original = json.loads(row[0])
        if payload.revision and payload.revision != original.get("revision"):
            raise HTTPException(status_code=409, detail="Dossier mis a jour. Recharger avant de statuer.")
        record["revision"] = original.get("revision")
        record["original_decision"] = original["decision"]
        connection.execute("INSERT INTO review_history VALUES (?)", (json.dumps(record),))
        connection.execute("DELETE FROM review_queue WHERE claim_id=?", (payload.claim_id,))
    return {"status": "saved", "record": record}
