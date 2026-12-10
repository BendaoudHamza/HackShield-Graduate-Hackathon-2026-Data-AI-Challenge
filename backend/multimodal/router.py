"""FastAPI router for direct multimodal analysis (owned by the multimodal part).

Douaa mounts it in backend/api/main.py with:
    from backend.multimodal.router import router as multimodal_router
    app.include_router(multimodal_router)

POST /api/v1/multimodal/analyze/{agent_name}   body: raw bytes, header x-filename
    Runs ONE specialist agent on ONE uploaded file and returns the contract
    AgentResult + UI artifacts (+ a sanitised PNG preview for images).
    This is an analysis sandbox for the UI: it does not create a claim, does
    not write any EvidenceStore and never reaches the arbiter.
GET  /api/v1/multimodal/capabilities
    Which engines are really available on this server (OpenAI configured, OCR installed).
"""

from __future__ import annotations

from backend.multimodal.common.env import getenv
import base64
import hashlib
import io
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

from backend.multimodal.agents import AudioAgent, DocumentAgent, VisionAgent
from backend.multimodal.audio.transcribe import audio_configured
from backend.multimodal.common import llm
from backend.multimodal.common.security import MAX_FILE_BYTES, sniff
from backend.multimodal.compat import AgentInput, AgentResult, AttachmentRef
from backend.multimodal.ocr.engines import rapidocr_available

router = APIRouter(prefix="/api/v1/multimodal", tags=["multimodal"])

ALLOWED = {
    "vision": {"svg", "png", "jpeg", "webp"},
    "document": {"pdf", "text", "png", "jpeg", "webp"},
    "audio": {"audio"},
}
_MEDIA = {"vision": "image", "document": "pdf", "audio": "audio"}
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class AnalyzeResponse(BaseModel):
    result: AgentResult
    artifacts: dict[str, Any]
    preview_png_base64: str | None = None
    detected_kind: str
    filename: str


class Capabilities(BaseModel):
    openai_vision: bool
    openai_document: bool
    vision_model: str | None
    document_model: str | None
    vlm_votes: int
    rapidocr: bool
    openai_audio: bool = False
    audio_model: str | None = None
    max_upload_bytes: int
    accepted: dict[str, list[str]]


@router.get("/capabilities", response_model=Capabilities)
def capabilities() -> Capabilities:
    return Capabilities(
        openai_vision=llm.llm_configured("VISION"),
        openai_document=llm.llm_configured("DOCUMENT"),
        # model ids are configuration, not secrets
        vision_model=getenv("OPENAI_MODEL_VISION") or None if llm.llm_configured("VISION") else None,
        document_model=getenv("OPENAI_MODEL_DOCUMENT") or None if llm.llm_configured("DOCUMENT") else None,
        vlm_votes=int(getenv("MM_VLM_VOTES", "3")),
        rapidocr=rapidocr_available(),
        openai_audio=audio_configured(),
        audio_model=getenv("OPENAI_MODEL_AUDIO") or None if audio_configured() else None,
        max_upload_bytes=MAX_FILE_BYTES,
        accepted={k: sorted(v) for k, v in ALLOWED.items()},
    )


def _preview(path: Path, kind: str) -> str | None:
    """Sanitised PNG preview (SVGs are never sent back as SVG)."""
    from backend.multimodal.contracts import ClaimFile
    from backend.multimodal.vision.agent import load_image

    try:
        _, png, _ = load_image(ClaimFile(file_id="preview", path=path, original_name=path.name))
    except Exception:
        return None
    return base64.b64encode(png).decode("ascii")


@router.post("/analyze/{agent_name}", response_model=AnalyzeResponse)
async def analyze(
    agent_name: Literal["vision", "document", "audio"],
    request: Request,
    x_filename: str = Header(min_length=1, max_length=200),
) -> AnalyzeResponse:
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="Fichier vide.")
    if len(body) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"Fichier trop volumineux (max {MAX_FILE_BYTES} octets).")
    display_name = _SAFE_NAME.sub("_", Path(x_filename).name)[:120] or "piece"
    kind = sniff(body, Path(display_name).suffix)
    if kind not in ALLOWED[agent_name]:
        raise HTTPException(status_code=415, detail=f"Type de contenu non accepte pour l'agent {agent_name} ({kind}).")

    sha = hashlib.sha256(body).hexdigest()
    with tempfile.TemporaryDirectory(prefix="mm-") as tmp:
        stored = Path(tmp) / f"{uuid.uuid4().hex}{Path(display_name).suffix.lower()[:8]}"
        stored.write_bytes(body)
        att = AttachmentRef(
            attachment_id=f"att-upload-{sha[:12]}", media_type=_MEDIA[agent_name],
            path=str(stored), filename=display_name, size_bytes=len(body), sha256=sha, source_ref_base=display_name,
        )
        agent = {"vision": VisionAgent, "document": DocumentAgent, "audio": AudioAgent}[agent_name]()
        agent_input = AgentInput(claim_id="SANDBOX", domain="auto", attachments=[att])
        import asyncio

        report = await asyncio.to_thread(agent.report, agent_input)
        preview = _preview(stored, kind) if kind in ALLOWED["vision"] else None
    return AnalyzeResponse(result=report.result, artifacts=report.artifacts, preview_png_base64=preview,
                           detected_kind=kind, filename=display_name)


# ---- measured results (read-only) -------------------------------------------------

class CaseMeasure(BaseModel):
    claim_id: str
    run: Literal["deterministic", "openai"]
    evidence_count: int
    agents: dict[str, str]  # agent_name -> status
    latency_ms: float
    llm_model: str | None
    measured_at: str


class VisionFinding(BaseModel):
    claim_id: str
    image: str
    method: str | None
    zone_raw: str | None
    vote: str | None  # "agree/votes"
    confidence: float


class Measurements(BaseModel):
    source: str
    cases: list[CaseMeasure]
    vlm_stability: dict[str, Any] | None
    # OCR benchmark summaries: "tuning" corpus and "heldout" corpus (never used to tune)
    ocr_benchmark: dict[str, dict[str, Any]] = {}
    vision_findings: list[VisionFinding] = []
    # VehiDE photo benchmark: summary only (protocol + aggregate metrics), never per-image rows
    vehide: dict[str, Any] | None = None


_VEHIDE_KEYS = ("benchmark", "split", "images", "protocol", "seed", "model", "votes", "wall_time_s", "workers", "notes", "summary")


@router.get("/measurements", response_model=Measurements)
def measurements() -> Measurements:
    """Expose results already measured by `python -m backend.multimodal.pipeline`.

    Nothing is computed or invented here: files absent -> empty list.
    """
    import datetime as dt
    import json

    from backend.multimodal.contracts import REPO_ROOT

    base = REPO_ROOT / "results" / "multimodal"
    cases: list[CaseMeasure] = []
    for run, folder in (("deterministic", base), ("openai", base / "openai")):
        for f in sorted(folder.glob("*.multimodal.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                results = d["results"]
            except (ValueError, KeyError):
                continue
            model = next((r["metrics"].get("model") for r in results if r["metrics"].get("model")), None)
            cases.append(CaseMeasure(
                claim_id=d["claim_id"], run=run, evidence_count=len(d.get("evidences", [])),  # type: ignore[arg-type]
                agents={r["agent_name"]: r["status"] for r in results},
                latency_ms=float(d.get("total_latency_ms", 0.0)), llm_model=model,
                measured_at=dt.datetime.fromtimestamp(f.stat().st_mtime, dt.timezone.utc).isoformat(),
            ))
    stab_file = base / "openai" / "vlm_stability.json"
    stability = json.loads(stab_file.read_text(encoding="utf-8")) if stab_file.exists() else None

    ocr: dict[str, dict[str, Any]] = {}
    for key, name in (("tuning", "ocr_benchmark.json"), ("heldout", "ocr_benchmark_heldout.json")):
        f = base / name
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            ocr[key] = {"engine": d["engine"], "corpus": d["corpus"], "overall": d["overall"],
                        "by_degradation": {k: {m: v[m] for m in ("cer_no_space_mean", "all_fields_ok_rate", "latency_ms_mean")}
                                           for k, v in d["by_degradation"].items()}}
        except (OSError, ValueError, KeyError):
            continue

    findings: list[VisionFinding] = []
    for f in sorted((base / "openai").glob("*.multimodal.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        for e in d.get("evidences", []):
            a = e.get("attributes", {})
            if e.get("source_type") == "image" and e["evidence_id"].endswith("-damage"):
                findings.append(VisionFinding(claim_id=d["claim_id"], image=e["source_ref"].split("#")[0],
                                              method=a.get("analysis_method"), zone_raw=a.get("zone_raw"),
                                              vote=a.get("vlm_vote"), confidence=e["confidence"]))
    vehide = None
    try:
        d = json.loads((base / "vehide_eval_test.json").read_text(encoding="utf-8"))
        vehide = {k: d[k] for k in _VEHIDE_KEYS if k in d}
    except (OSError, ValueError):
        pass

    return Measurements(source="results/multimodal (pipeline executions)", cases=cases, vlm_stability=stability,
                        ocr_benchmark=ocr, vision_findings=findings, vehide=vehide)
