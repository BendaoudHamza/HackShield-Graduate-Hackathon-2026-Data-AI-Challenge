"""HTTP entry point for the VeriClaim prototype.

POST /claims stores the uploaded files, builds the claims layout the pipeline reads (the uploaded form, with its
attachments replaced by the files actually received), runs the deterministic pipeline (orchestrator.run_claim) and
returns the stages, the decision, the evidence and the fraud assessment.

The whole pipeline runs, including the damage detector (YOLO) on raster photos when it can be loaded (weights,
SHA-256, ultralytics: see vision_yolo.load_detector_checked) and OCR on scanned PDFs when the ``ocr`` extra is
installed. ``VERICLAIM_DETECTOR=off`` disables the detector. GET /health reports both, and the reason when the
detector is not loaded; the pipeline records the same reason in the image stage instead of failing.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import shutil
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from vericlaim.contract.index import ContractIndex
from vericlaim.ingest.adapters import ClaimLoadError, _guess_declared_type, load_claims, load_policies
from vericlaim.orchestrator import RunConfig, run_claim, write_result

UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", "uploads"))
CONTRACT_PATH = Path(os.environ.get("CONTRACT_PATH", "data/synthetic-dataset/contracts/auto-policy-synthetic.md"))
POLICIES_PATH = Path(os.environ.get("POLICIES_PATH", "data/synthetic-dataset/policies.json"))
CLAIM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")

app = FastAPI(title="VeriClaim API")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


_DETECTOR_LOCK = threading.Lock()  # one shared YOLO model; requests run in a thread pool


@lru_cache(maxsize=1)
def _detector() -> tuple[Any, str]:
    """``(detector, "loaded")`` or ``(None, reason)``, loaded once (first request or first /health)."""
    if os.environ.get("VERICLAIM_DETECTOR", "on").strip().lower() in {"0", "off", "false", "no"}:
        return None, "vision disabled by configuration"
    from vericlaim.specialists.vision_yolo import load_detector_checked

    return load_detector_checked()


def _ocr_available() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("rapidocr_onnxruntime", "pypdfium2"))


@lru_cache(maxsize=1)
def _pipeline_state():
    """Contract index and policies, loaded once."""
    return ContractIndex(CONTRACT_PATH), load_policies(POLICIES_PATH)


def _safe_name(name: str | None, fallback: str) -> str:
    return Path(name or fallback).name or fallback


async def _save(files: list[UploadFile], folder: str, target: Path) -> list[str]:
    """Store uploads under target/<folder>, return their paths relative to claims.json."""
    (target / folder).mkdir(parents=True, exist_ok=True)
    paths = []
    for i, upload in enumerate(files):
        name = f"{i + 1:02d}-{_safe_name(upload.filename, f'file-{i + 1}')}"
        (target / folder / name).write_bytes(await upload.read())
        paths.append(f"{folder}/{name}")
    return paths


def _select_entry(raw: Any, claim_id: str) -> dict:
    entries = raw if isinstance(raw, list) else [raw]
    for entry in entries:
        if isinstance(entry, dict) and entry.get("claim_id") == claim_id:
            return entry
    raise HTTPException(status_code=422, detail=f"The claim form does not contain claim {claim_id}")


def _with_uploaded_attachments(entry: dict, paths: list[str]) -> dict:
    """Replace the form's attachments with the files actually received (missing files stay missing)."""
    if isinstance(entry.get("policy"), dict):  # sample_v1 layout: [{type, path}]
        return {**entry, "attachments": [{"type": _guess_declared_type(p), "path": p} for p in paths]}
    return {**entry, "attachments": paths}  # synthetic_v1 layout: [path]


def _process(claim_id: str, target: Path, form_bytes: bytes, form_error: str | None, paths: list[str]):
    if form_error is not None:
        loaded: Any = ClaimLoadError(claim_id, form_error)
    else:
        entry = _with_uploaded_attachments(_select_entry(json.loads(form_bytes), claim_id), paths)
        claims_file = target / "claims.json"
        claims_file.write_text(json.dumps([entry], ensure_ascii=False, indent=2), encoding="utf-8")
        loaded = load_claims(claims_file)[0]
    index, policies = _pipeline_state()
    detector, reason = _detector()
    with _DETECTOR_LOCK if detector is not None else contextlib.nullcontext():
        res = run_claim(loaded, policies, index, RunConfig(), detector=detector, detector_reason=reason)
    write_result(res, target / "result")
    return res


@app.get("/health")
def health() -> dict[str, Any]:
    detector, reason = _detector()
    return {"status": "ok", "detector": reason, "detector_loaded": detector is not None, "ocr": _ocr_available()}


@app.post("/claims", status_code=201)
async def submit_claim(
    claim_id: str = Form(...),
    claim_form: UploadFile = File(...),
    images: list[UploadFile] = File(default=[]),
    documents: list[UploadFile] = File(default=[]),
) -> dict[str, Any]:
    if not CLAIM_ID_RE.match(claim_id):
        raise HTTPException(status_code=422, detail="Invalid claim_id")

    target = UPLOAD_DIR / claim_id
    if target.exists():
        shutil.rmtree(target)  # a resubmission replaces the previous files for this claim
    target.mkdir(parents=True)

    form_name = _safe_name(claim_form.filename, "claim-form.json")
    form_bytes = await claim_form.read()
    (target / "form").mkdir()
    (target / "form" / form_name).write_bytes(form_bytes)
    paths = [*await _save(images, "images", target), *await _save(documents, "documents", target)]

    form_error = None
    try:
        json.loads(form_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        form_error = f"the claim form is not valid JSON: {exc}"

    res = await run_in_threadpool(_process, claim_id, target, form_bytes, form_error, paths)
    d = res.decision
    return {
        "claim_id": claim_id,
        "status": "processed",
        "message": f"Decision: {d.decision} ({d.route})",
        "decision": d.model_dump(mode="json"),
        "stages": res.trace["stages"],
        "evidence": [
            {"evidence_id": e.evidence_id, "source_type": e.source_type, "source_ref": e.source_ref,
             "claim": e.claim, "confidence": e.confidence, "method": e.method, "produced_by": e.produced_by}
            for e in res.store.evidences
        ],
        "consistency": {"status": res.store.consistency.status, "issues": res.store.consistency.issues},
        "fraud": {"score": res.store.fraud.score, "risk_level": res.store.fraud.risk_level,
                  "signals": res.store.fraud.signals, "assessable": res.store.fraud.assessable},
        "validation": res.trace["validation"],
        "total_ms": res.trace["total_ms"],
    }
