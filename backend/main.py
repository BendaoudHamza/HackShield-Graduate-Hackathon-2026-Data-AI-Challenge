"""FastAPI backend serving the VeriClaim API, review queue, media, and static UI."""

from __future__ import annotations

import asyncio
import json
import os
import re
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.formparsers import MultiPartException

from backend.config import (
    DOCUMENT_EXTENSIONS,
    IMAGE_EXTENSIONS,
    get_max_upload_bytes,
    get_max_upload_files,
    get_ollama_embed_model,
    get_ollama_llm_model,
    get_uploads_dir,
    get_vericlaim_db_path,
    get_yolo_model_path,
    is_offline_mode,
)
from backend.orchestrator import process_claim
from backend.reasoning.llm_client import check_ollama_reachable
from backend.storage import VeriClaimStorage
from backend.utils import extract_claim_id, is_live_letter_source

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DATA_ROOT = (_REPO_ROOT / "data").resolve()
_SYNTHETIC_DIR = (_DATA_ROOT / "synthetic-dataset").resolve()
_SYNTHETIC_CLAIMS_PATH = _SYNTHETIC_DIR / "claims.json"
_FRONTEND_DIR = _REPO_ROOT / "frontend"

_UPLOAD_FIELD_EXTS = {
    "images": IMAGE_EXTENSIONS,
    "documents": DOCUMENT_EXTENSIONS,
}
_SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9_.-]+")
_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_MAX_FILENAME_STEM = 80
_MAX_TOKEN_LEN = 64
_UPLOAD_CHUNK_BYTES = 64 * 1024

_STORAGE_CACHE: tuple[Path, VeriClaimStorage] | None = None


class ReviewActionRequest(BaseModel):
    """Human reviewer triage action payload."""

    action: Literal[
        "approve_covered",
        "reject_not_covered",
        "escalate_siu",
        "request_documents",
    ]
    reviewer_notes: str = Field(default="")


def _get_storage() -> VeriClaimStorage:
    """Return a cached VeriClaimStorage for the active VERICLAIM_DB_PATH."""
    global _STORAGE_CACHE
    target_path = get_vericlaim_db_path()
    if _STORAGE_CACHE is None or _STORAGE_CACHE[0] != target_path:
        storage = VeriClaimStorage(target_path)
        storage.init_db()
        _STORAGE_CACHE = (target_path, storage)
    return _STORAGE_CACHE[1]


def _uploads_root() -> Path:
    path = get_uploads_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sanitize_token(value: str, fallback: str = "item") -> str:
    cleaned = _SAFE_TOKEN_RE.sub("_", Path(value).name).strip("._")[:_MAX_TOKEN_LEN]
    if not cleaned:
        return fallback
    if cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        return f"{fallback}_{cleaned}"
    return cleaned


def _sanitize_filename(filename: str, idx: int) -> str:
    """Return a safe ASCII filename with one extension and a bounded stem."""
    raw_name = Path(str(filename).replace("\\", "/")).name
    stem_raw, suffix_raw = os.path.splitext(raw_name)
    stem_ascii = (
        unicodedata.normalize("NFKD", stem_raw)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem_ascii).strip("._-")
    stem = stem[:_MAX_FILENAME_STEM] or f"file_{idx}"
    if stem.upper() in _WINDOWS_RESERVED_NAMES:
        stem = f"file_{idx}_{stem}"
    suffix = re.sub(r"[^A-Za-z0-9]+", "", suffix_raw).lower()
    return f"{stem}.{suffix}" if suffix else stem


def _yolo_ready() -> bool:
    return get_yolo_model_path().is_file()


def _resolve_base_dir_for_claim(claim: dict[str, Any]) -> Path:
    attachments = claim.get("attachments") or claim.get("pieces_jointes") or []
    if isinstance(attachments, list):
        for entry in attachments:
            raw = entry if isinstance(entry, str) else ""
            normalized = raw.replace("\\", "/")
            if normalized.startswith("../"):
                return _SYNTHETIC_DIR
            if raw and not Path(raw).is_absolute() and (_REPO_ROOT / raw).exists():
                return _REPO_ROOT
    return _SYNTHETIC_DIR


def _build_media_list(
    claim_id: str,
    claim: dict[str, Any],
    evidence_store: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    evidences = evidence_store.get("evidences", []) if evidence_store else []
    by_ref: dict[str, list[dict[str, Any]]] = {}
    for ev in evidences:
        ref = ev.get("source_ref")
        if ref:
            by_ref.setdefault(Path(str(ref)).name, []).append(ev)

    attachments = claim.get("attachments") or claim.get("pieces_jointes") or []
    media: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    if isinstance(attachments, list):
        for entry in attachments:
            raw = entry if isinstance(entry, str) else str(entry.get("path", ""))
            if not raw:
                continue
            name = Path(raw).name
            if name in seen_names:
                continue
            seen_names.add(name)
            suffix = Path(name).suffix.lower()
            kind = "image" if suffix in IMAGE_EXTENSIONS else "document"
            matched = by_ref.get(name, [])
            detections: list[dict[str, Any]] = []
            evidence_id: str | None = None
            for ev in matched:
                evidence_id = evidence_id or ev.get("evidence_id")
                dets = (ev.get("attributes") or {}).get("detections")
                if isinstance(dets, list):
                    detections.extend(dets)
            media.append(
                {
                    "filename": name,
                    "kind": kind,
                    "url": f"/api/claims/{claim_id}/media/{name}",
                    "evidence_id": evidence_id,
                    "detections": detections,
                }
            )
    return media


def _enrich_record(record: dict[str, Any]) -> dict[str, Any]:
    return {
        **record,
        "media": _build_media_list(
            record["claim_id"], record["claim"], record.get("evidence_store")
        ),
    }


async def _read_bounded_upload(upload: Any, max_bytes: int) -> bytes:
    """Read an uploaded file in chunks so oversized bodies fail without unbounded buffering."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File {upload.filename} exceeds {max_bytes} bytes.",
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail=f"Empty upload: {upload.filename}.")
    return data


async def _parse_multipart_claim(
    request: Request,
    use_offline: bool,
) -> tuple[dict[str, Any], Path, bool]:
    max_bytes = get_max_upload_bytes()
    max_files = get_max_upload_files()
    declared_length = request.headers.get("content-length")
    if (
        declared_length
        and declared_length.isdigit()
        and int(declared_length) > max_bytes * max_files
    ):
        raise HTTPException(
            status_code=413, detail="Upload exceeds the configured size limit."
        )
    try:
        form = await request.form(max_files=max_files + 1, max_fields=64)
    except MultiPartException as exc:
        raise HTTPException(
            status_code=400, detail=f"Invalid multipart form: {exc}"
        ) from exc

    raw_offline = form.get("offline")
    if isinstance(raw_offline, str) and raw_offline.strip():
        use_offline = raw_offline.strip().lower() in ("1", "true", "yes", "on")

    raw_claim_json = form.get("claim_json")
    if not isinstance(raw_claim_json, str) or not raw_claim_json.strip():
        raise HTTPException(status_code=400, detail="Missing claim_json form field.")
    try:
        claim = json.loads(raw_claim_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid claim_json: {exc}") from exc
    if not isinstance(claim, dict):
        raise HTTPException(
            status_code=400, detail="claim_json must decode to a JSON object."
        )

    claim_id = extract_claim_id(claim)
    safe_cid = _sanitize_token(claim_id, fallback="UPLOAD")
    upload_dir = (_uploads_root() / safe_cid).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    existing_atts = claim.get("attachments")
    attachments: list[str] = list(existing_atts) if isinstance(existing_atts, list) else []

    saved_names = await _save_uploaded_files(form, upload_dir, max_files=max_files, max_bytes=max_bytes)
    attachments.extend(saved_names)
    claim["attachments"] = attachments
    return claim, upload_dir, use_offline


async def _save_uploaded_files(
    form: Any,
    upload_dir: Path,
    *,
    max_files: int,
    max_bytes: int,
) -> list[str]:
    uploaded: list[tuple[str, Any]] = []
    for field_name in ("images", "documents"):
        uploaded.extend(
            (field_name, item)
            for item in form.getlist(field_name)
            if hasattr(item, "read") and getattr(item, "filename", None)
        )
    if len(uploaded) > max_files:
        raise HTTPException(
            status_code=413,
            detail=f"At most {max_files} files may be uploaded per claim.",
        )

    saved: list[str] = []
    for idx, (field_name, upload) in enumerate(uploaded, start=1):
        original_suffix = Path(str(upload.filename).replace("\\", "/")).suffix.lower()
        if original_suffix not in _UPLOAD_FIELD_EXTS[field_name]:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported {field_name} file type: {original_suffix or 'none'}.",
            )
        data = await _read_bounded_upload(upload, max_bytes)
        safe_name = _sanitize_filename(str(upload.filename), idx)
        dest = (upload_dir / safe_name).resolve()
        if not dest.is_relative_to(upload_dir):
            raise HTTPException(status_code=400, detail="Invalid upload filename.")
        if dest.exists():
            safe_name = f"{idx}_{safe_name}"
            dest = (upload_dir / safe_name).resolve()
        await asyncio.to_thread(dest.write_bytes, data)
        saved.append(safe_name)
    return saved


async def _parse_json_claim(request: Request) -> tuple[dict[str, Any], Path]:
    try:
        claim = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Malformed JSON body: {exc}") from exc
    if not isinstance(claim, dict):
        raise HTTPException(
            status_code=400, detail="Request JSON body must be an object."
        )
    return claim, _resolve_base_dir_for_claim(claim)


async def _run_pipeline_with_storage(
    claim: dict[str, Any],
    *,
    base_dir: Path,
    storage: VeriClaimStorage,
    offline: bool,
    allow_inline_policy: bool = False,
) -> dict[str, Any]:
    store, result = await process_claim(
        claim,
        base_dir=base_dir,
        storage=storage,
        offline=offline,
        allow_inline_policy=allow_inline_policy,
    )

    mode = (
        "offline"
        if (offline or not is_live_letter_source(result.letter_source))
        else "live"
    )
    saved = await asyncio.to_thread(
        storage.save_claim_run, claim, store, result, mode=mode
    )
    return _enrich_record(saved)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    del app
    _get_storage()
    yield


app = FastAPI(
    title="VeriClaim API",
    description="Auditable multimodal auto-claims adjudication and triage service.",
    version="1.0.0",
    lifespan=_lifespan,
)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    storage = _get_storage()
    offline_env = is_offline_mode()
    ollama_ok = await check_ollama_reachable(timeout_s=0.8)
    total_claims = await asyncio.to_thread(storage.count_claims)
    return {
        "status": "ok",
        "offline_mode": offline_env or not ollama_ok,
        "ollama_reachable": ollama_ok,
        "yolo_model_ready": _yolo_ready(),
        "llm_model": get_ollama_llm_model(),
        "embed_model": get_ollama_embed_model(),
        "total_claims": total_claims,
    }


@app.get("/api/claims")
def list_claims(
    decision: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    route: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    storage = _get_storage()
    return storage.list_claims(
        decision=decision, review_status=review_status, route=route
    )


@app.post("/api/claims/seed")
async def seed_synthetic_claims(
    offline: bool | None = Query(default=None),
) -> list[dict[str, Any]]:
    if not _SYNTHETIC_CLAIMS_PATH.is_file():
        raise HTTPException(status_code=404, detail="Synthetic dataset not found.")

    claims = json.loads(_SYNTHETIC_CLAIMS_PATH.read_text(encoding="utf-8"))
    storage = _get_storage()
    use_offline = (
        offline
        if offline is not None
        else (is_offline_mode() or not await check_ollama_reachable(timeout_s=0.5))
    )

    seeded: list[dict[str, Any]] = []
    for claim in claims:
        record = await _run_pipeline_with_storage(
            claim,
            base_dir=_SYNTHETIC_DIR,
            storage=storage,
            offline=use_offline,
            allow_inline_policy=False,
        )
        seeded.append(
            {
                "claim_id": record["claim_id"],
                "decision": record["decision"]["decision"],
                "route": record["decision"]["route"],
                "fraud_score": record["decision"]["fraud_score"],
                "review_status": record["review_status"],
            }
        )
    return seeded


@app.post("/api/claims/evaluate")
async def evaluate_claim(
    request: Request,
    offline: bool | None = Query(default=None),
) -> dict[str, Any]:
    storage = _get_storage()
    use_offline = (
        offline
        if offline is not None
        else (is_offline_mode() or not await check_ollama_reachable(timeout_s=0.5))
    )
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        claim, base_dir, use_offline = await _parse_multipart_claim(request, use_offline)
    else:
        claim, base_dir = await _parse_json_claim(request)

    record = await _run_pipeline_with_storage(
        claim,
        base_dir=base_dir,
        storage=storage,
        offline=use_offline,
        allow_inline_policy=False,
    )
    return {
        "claim_id": record["claim_id"],
        "claim": record["claim"],
        "evidence_store": record["evidence_store"],
        "decision": record["decision"],
        "review_status": record["review_status"],
        "audit_events": record["audit_events"],
        "media": record["media"],
    }


@app.get("/api/claims/{claim_id}")
def get_claim_detail(claim_id: str) -> dict[str, Any]:
    storage = _get_storage()
    record = storage.get_claim(claim_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found.")
    return _enrich_record(record)


def _media_file_response(path: Path) -> FileResponse:
    headers = {"X-Content-Type-Options": "nosniff"}
    if path.suffix.lower() == ".svg":
        headers["Content-Security-Policy"] = "sandbox"
    return FileResponse(path=path, headers=headers)


@app.get("/api/claims/{claim_id}/media/{filename}")
def get_claim_media(claim_id: str, filename: str) -> FileResponse:
    if (
        not filename
        or ".." in filename
        or "/" in filename
        or "\\" in filename
        or Path(filename).name != filename
    ):
        raise HTTPException(status_code=400, detail="Invalid media filename.")

    storage = _get_storage()
    record = storage.get_claim(claim_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found.")

    safe_cid = _sanitize_token(claim_id, fallback="UPLOAD")
    upload_dir = (_uploads_root() / safe_cid).resolve()
    upload_candidate = (upload_dir / filename).resolve()
    if upload_candidate.is_relative_to(upload_dir) and upload_candidate.is_file():
        return _media_file_response(upload_candidate)

    # Check attachments under data/ for seeded / repo claims
    claim = record["claim"]
    attachments = claim.get("attachments") or claim.get("pieces_jointes") or []
    base_dir = _resolve_base_dir_for_claim(claim)
    if isinstance(attachments, list):
        for entry in attachments:
            raw = entry if isinstance(entry, str) else str(entry.get("path", ""))
            if Path(raw).name != filename:
                continue
            for root in (base_dir, _SYNTHETIC_DIR, _REPO_ROOT):
                candidate = (root / raw).resolve()
                if candidate.is_relative_to(_DATA_ROOT) and candidate.is_file():
                    return _media_file_response(candidate)

    raise HTTPException(
        status_code=404, detail=f"Media '{filename}' not found for claim {claim_id}."
    )


@app.post("/api/claims/{claim_id}/review")
def review_claim(claim_id: str, payload: ReviewActionRequest) -> dict[str, Any]:
    storage = _get_storage()
    try:
        updated = storage.record_review_action(
            claim_id, payload.action, payload.reviewer_notes
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Claim {claim_id} not found.")
    return _enrich_record(updated)


def _read_optional_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@app.get("/api/metrics")
def get_metrics() -> dict[str, Any]:
    storage = _get_storage()
    eval_report = _read_optional_json(_REPO_ROOT / "results" / "eval-report.json")
    vision_metrics = (
        _read_optional_json(_REPO_ROOT / "results" / "vision" / "vehide_metrics.json")
        or _read_optional_json(_REPO_ROOT / "models" / "vehide_metrics.json")
    )
    rag_benchmark = _read_optional_json(_REPO_ROOT / "results" / "rag-benchmark.json")
    return {
        "eval_report": eval_report,
        "vision_metrics": vision_metrics,
        "rag_benchmark": rag_benchmark,
        "queue_counts": storage.queue_counts(),
    }


if (_FRONTEND_DIR / "index.html").is_file():
    app.mount(
        "/",
        StaticFiles(directory=str(_FRONTEND_DIR), html=True),
        name="frontend",
    )
