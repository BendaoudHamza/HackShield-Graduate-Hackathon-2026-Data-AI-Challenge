"""VeriClaim backend (FastAPI): runs the real pipeline + vision model and serves the web/ frontend.

pip install fastapi "uvicorn[standard]" python-multipart
python api/server.py            ->  http://127.0.0.1:8000
"""
import copy, json, shutil, sys, tempfile, threading, time
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from vericlaim.extractors.image import MIN_VISION_CONF  # noqa: E402
from vericlaim.letter import draft_letter  # noqa: E402
from vericlaim.pipeline import load_inputs, process_claim  # noqa: E402
from vericlaim.vision.backends import load_default_vision  # noqa: E402
from vericlaim.vision.phash import PhotoRegistry  # noqa: E402

DS = ROOT / "data" / "synthetic-dataset"
claims, policies, clauses = load_inputs(DS)
by_id = {c["claim_id"]: c for c in claims}
vision = load_default_vision()  # None if models/vision.json is missing -> photos go to human review
registry, lock = PhotoRegistry(), threading.Lock()
PHOTO_EXT, DOC_EXT, MAX_MB = {".jpg", ".jpeg", ".png", ".webp", ".svg"}, {".txt", ".pdf"}, 10
LABELS = {"CLM-SYN-001": "Collision complète", "CLM-SYN-002": "Devis manquant",
          "CLM-SYN-003": "Contradictions", "CLM-SYN-004": "Panne mécanique"}

app = FastAPI(title="VeriClaim API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def pack(decision, store) -> dict:
    out = {"decision": json.loads(decision.model_dump_json()), "min_vision_conf": MIN_VISION_CONF,
           "vision_model": vision.name if vision else None, "evidences": [], "clauses": [], "photos": [],
           "fraud": None, "letter": ""}
    if store is None:
        return out
    cited = set(decision.citations)
    for e in store.evidences:
        d = e.model_dump(mode="json")
        d["source_ref"], d["cited"] = Path(d["source_ref"]).name, e.evidence_id in cited
        out["evidences"].append(d)
        if e.source_type == "image" and "severity" in e.attributes:
            a = e.attributes
            out["photos"].append({"name": Path(e.source_ref).name, "severity": a.get("severity"), "damage_pct": a.get("damage_pct"),
                                  "classes": a.get("classes", []), "confidence": e.confidence, "model": a.get("model"),
                                  "low_quality": a.get("error") == "low_quality", "reused_in": a.get("reused_in", [])})
    out["clauses"] = [{"clause_id": h.clause_id, "title": h.title, "score": h.score, "text": clauses.get(h.clause_id).text,
                       "cited": h.clause_id in cited} for h in store.clauses]
    out["fraud"] = store.fraud.model_dump(mode="json")
    out["letter"] = draft_letter(decision, store, clauses)
    return out


@app.get("/api/health")
def health():
    return {"status": "ok", "vision_model": vision.name if vision else None, "min_vision_conf": MIN_VISION_CONF}


@app.get("/api/policies")
def get_policies():
    return [json.loads(p.model_dump_json()) for p in policies.values()]


@app.get("/api/samples")
def samples():
    return [{"claim_id": c["claim_id"], "label": LABELS.get(c["claim_id"], c["claim_id"]), "amount": c["estimated_amount_eur"],
             "type": c["incident"]["type"]} for c in claims]


@app.post("/api/samples/{claim_id}")
def run_sample(claim_id: str):
    if claim_id not in by_id:
        raise HTTPException(404, "Dossier inconnu")
    with lock:
        return pack(*process_claim(copy.deepcopy(by_id[claim_id]), policies, clauses, DS, vision=vision, registry=registry))


@app.post("/api/registry/reset")
def reset_registry():
    with lock:
        registry._seen.clear()
    return {"ok": True}


@app.post("/api/analyze")
async def analyze(policy_id: str = Form(...), incident_date: str = Form(...), incident_type: str = Form("collision"),
                  description: str = Form(""), amount_eur: float = Form(...),
                  photos: List[UploadFile] = File(default=[]), estimate: Optional[UploadFile] = File(default=None)):
    tmp = Path(tempfile.mkdtemp(prefix="vericlaim_"))
    try:
        att = []
        files = [(f, f"photo{i}", PHOTO_EXT) for i, f in enumerate(photos, 1)] + ([(estimate, "estimate", DOC_EXT)] if estimate else [])
        for f, stem, allowed in files:
            if not f.filename:
                continue
            ext = Path(f.filename).suffix.lower()
            data = await f.read()
            if ext not in allowed:
                raise HTTPException(400, f"Type de fichier non accepté : {f.filename}")
            if len(data) > MAX_MB * 1024 * 1024:
                raise HTTPException(400, f"Fichier trop lourd (max {MAX_MB} Mo) : {f.filename}")
            (tmp / f"{stem}{ext}").write_bytes(data)
            att.append(str(tmp / f"{stem}{ext}"))
        raw = {"claim_id": time.strftime("CLM-WEB-%Y%m%d-%H%M%S"), "policy_id": policy_id,
               "incident": {"date": incident_date, "type": incident_type, "description": description},
               "estimated_amount_eur": amount_eur, "attachments": att, "reported_by": "policyholder"}
        with lock:
            return pack(*process_claim(raw, policies, clauses, DS, vision=vision, registry=registry))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
