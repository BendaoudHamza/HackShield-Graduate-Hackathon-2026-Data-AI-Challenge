"""VeriClaim web app (FastAPI). Run over HTTPS with:  python scripts/serve.py

Security measures (see docs/SECURITY.md):
  * HTTPS (TLS cert from scripts/generate_cert.py) + HSTS, HTTP->HTTPS redirect server
  * self-hosted CAPTCHA on claim submission (HMAC token, 5 min, single use)
  * per-IP rate limiting, request-size limit, extension + magic-byte checks, random server-side filenames
  * strict security headers (CSP without inline scripts, nosniff, frame deny, no referrer)
  * reviewer endpoints protected by a token from .env (VERICLAIM_REVIEWER_TOKEN)
  * no secret or personal data committed; uploads stay in var/ (git-ignored)
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from vericlaim import perturb
from vericlaim.config import ROOT, SYNTHETIC_DIR, UPLOAD_DIR
from vericlaim.doc_classifier import get_service
from vericlaim.pipeline import Pipeline, compact_decision, load_policies
from vericlaim.storage import CaseStore
from vericlaim.text_extract import SUPPORTED_DOC_EXT
from vericlaim.vision import VIEWS, get_analyzer

from .captcha import Captcha

STATIC = Path(__file__).parent / "static"
MAX_BODY = 60 * 1024 * 1024
MAX_FILE = 15 * 1024 * 1024
PHOTO_EXT = {".jpg", ".jpeg", ".png"}
MAGIC = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".wav": b"RIFF", ".ogg": b"OggS",
         ".flac": b"fLaC"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac"}
CLAIM_RE = re.compile(r"^[A-Z0-9-]{3,64}$")


def _load_env(path: Path = ROOT / ".env") -> None:
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()
SECRET = os.environ.get("VERICLAIM_SECRET") or secrets.token_hex(32)
REVIEWER_TOKEN = os.environ.get("VERICLAIM_REVIEWER_TOKEN") or secrets.token_urlsafe(18)
if not os.environ.get("VERICLAIM_REVIEWER_TOKEN"):
    print(f"[vericlaim] VERICLAIM_REVIEWER_TOKEN not set - temporary reviewer token: {REVIEWER_TOKEN}")


class RateLimiter:
    def __init__(self):
        self.hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, ip: str, bucket: str, limit: int, window: float = 60.0) -> bool:
        now = time.time()
        with self.lock:
            q = self.hits[(ip, bucket)]
            while q and q[0] < now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


def create_app(pipeline: Pipeline | None = None, case_store: CaseStore | None = None,
               upload_dir: Path = UPLOAD_DIR, captcha_secret: bytes | None = None) -> FastAPI:
    app = FastAPI(title="VeriClaim", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    cases = case_store or CaseStore()
    state = {"pipe": pipeline}
    lock = threading.Lock()
    app.state.captcha = Captcha(captcha_secret or SECRET.encode())
    app.state.limiter = RateLimiter()
    app.state.reviewer_token = REVIEWER_TOKEN

    # The pipeline (and its models) is built at the first claim, not at import: the server
    # starts in a second and /api/health answers even if a model file is missing.
    def pipe() -> Pipeline:
        with lock:
            if state["pipe"] is None:
                state["pipe"] = Pipeline(case_store=cases)
            if state["pipe"].cases is None:
                state["pipe"].cases = cases
            return state["pipe"]

    @app.middleware("http")
    async def security(request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > MAX_BODY:
            return JSONResponse({"detail": "requete trop volumineuse"}, status_code=413)
        resp = await call_next(request)
        h = resp.headers
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        # Strict CSP: only our own scripts and styles, no inline code. That blocks injected
        # <script> even if a malicious file name or description reached the page. (It is also
        # why app.js sets widths through element.style instead of inline style attributes.)
        h["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self'; "
                                        "script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
                                        "form-action 'self'")
        if request.url.scheme == "https":
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith("/api/"):
            h["Cache-Control"] = "no-store"
        return resp

    def limit(request: Request, bucket: str, n: int):
        ip = request.client.host if request.client else "?"
        if not app.state.limiter.allow(ip, bucket, n):
            raise HTTPException(429, "trop de requetes, reessayez dans une minute")

    async def save_upload(f: UploadFile, dest_dir: Path, stem: str, allowed: set[str]) -> Path:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in allowed:
            raise HTTPException(400, f"{stem} : extension {ext or '?'} refusee ({', '.join(sorted(allowed))})")
        data = await f.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise HTTPException(413, f"{stem} : fichier > 15 Mo")
        if not data:
            raise HTTPException(400, f"{stem} : fichier vide")
        # Check the first bytes, not only the extension: a script renamed photo.jpg is refused.
        if ext in MAGIC and not data.startswith(MAGIC[ext]):
            raise HTTPException(400, f"{stem} : le contenu ne correspond pas a l'extension {ext}")
        dest_dir.mkdir(parents=True, exist_ok=True)
        p = dest_dir / f"{stem}{ext}"  # server-side name, never the client's
        p.write_bytes(data)
        return p

    def check_reviewer(token: str | None):
        # compare_digest takes the same time whatever the first wrong character is, so the
        # token cannot be guessed letter by letter by timing the answers.
        if not token or not hmac.compare_digest(token, app.state.reviewer_token):
            raise HTTPException(401, "jeton reviewer invalide")

    # ----------------------------------------------------------------- routes
    @app.get("/api/health")
    def health():
        return {"status": "ok", "document_classifier": get_service().status() if os.environ.get(
            "VERICLAIM_HEALTH_LOAD", "1") == "1" else "skipped", "vision": get_analyzer().available()}

    @app.get("/api/captcha")
    def captcha(request: Request):
        limit(request, "captcha", 30)
        c = app.state.captcha.new()
        return {"token": c["token"], "image": c["image"], "expires_in": c["expires_in"]}

    @app.get("/api/policies")
    def policies():
        return list(load_policies().values())

    @app.post("/api/documents/classify")
    async def classify(request: Request, file: UploadFile = File(...)):
        limit(request, "classify", 20)
        tmp = upload_dir / "_classify" / uuid.uuid4().hex
        try:
            p = await save_upload(file, tmp, "document", SUPPORTED_DOC_EXT)
            v = get_service().classify_file(p).to_dict()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        msg = {"accepted": "Document accepte : devis de reparation automobile.",
               "rejected": "Document refuse : ce n'est pas un devis de reparation automobile.",
               "manual_review": "Document incertain : il sera verifie par un gestionnaire."}[v["status"]]
        return {"message": msg, **v}

    jobs: dict[str, dict] = {}
    # One claim at a time: each claim already runs 5 agents in parallel and the vision/OCR models
    # use all CPU cores; two claims at once would just make both twice slower.
    job_pool = __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers=1)  # 1 claim at a time on CPU

    @app.post("/api/claims")
    async def submit_claim(
        request: Request,
        captcha_token: str = Form(...), captcha_answer: str = Form(...),
        policy_id: str = Form(...), incident_date: str = Form(...), incident_type: str = Form(...),
        description: str = Form(...), declared_amount: float = Form(...),
        vehicle_model: str = Form(""), damaged_area: str = Form(""), quotation_date: str = Form(""),
        vehicle_plate: str = Form(""), insured_vehicle: str = Form(""), third_party: str = Form(""),
        currency: str = Form("EUR"), requested_reimbursement: str = Form(""), run_async: str = Form(""),
        photo_main: UploadFile | None = File(None),
        photo_front: UploadFile | None = File(None), photo_rear: UploadFile | None = File(None),
        photo_left: UploadFile | None = File(None), photo_right: UploadFile | None = File(None),
        photo_top: UploadFile | None = File(None), estimate: UploadFile | None = File(None),
        constat: UploadFile | None = File(None), contract: UploadFile | None = File(None),
        registration: UploadFile | None = File(None), identity: UploadFile | None = File(None),
        audio: UploadFile | None = File(None),
    ):
        # Public form: rate limit + CAPTCHA before any file is written or any model runs, so a
        # bot cannot fill the disk or keep the CPU busy.
        limit(request, "claims", 6)
        ok, why = app.state.captcha.verify(captcha_token, captcha_answer)
        if not ok:
            raise HTTPException(400, f"CAPTCHA : {why}")
        if len(description) > 2000:
            raise HTTPException(400, "description trop longue")
        if insured_vehicle not in ("", "A", "B"):
            raise HTTPException(400, "vehicule assure : A, B ou vide")
        if currency not in ("EUR", "MAD"):
            raise HTTPException(400, "devise : EUR ou MAD")
        try:
            req = float(requested_reimbursement) if requested_reimbursement.strip() else None
        except ValueError:
            raise HTTPException(400, "remboursement demande invalide")
        cid = f"CLM-WEB-{time.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        d = upload_dir / cid
        atts = []
        photos = {"auto": photo_main, "front": photo_front, "rear": photo_rear, "left": photo_left,
                  "right": photo_right, "top": photo_top}
        for view, f in photos.items():
            if f is not None and f.filename:
                p = await save_upload(f, d, f"photo-{view}", PHOTO_EXT)
                atts.append({"path": str(p), "type": "image", "view": None if view == "auto" else view})
        for role, f, stem in (("repair_estimate", estimate, "repair-estimate"), ("constat", constat, "constat"),
                              ("contract", contract, "contract"), ("registration", registration, "carte-grise"),
                              ("identity", identity, "piece-identite")):
            if f is not None and f.filename:
                p = await save_upload(f, d, stem, SUPPORTED_DOC_EXT)
                atts.append({"path": str(p), "type": "document", "role": role})
        if audio is not None and audio.filename:
            p = await save_upload(audio, d, "declaration-audio", AUDIO_EXT | {".txt"})
            atts.append({"path": str(p), "type": "audio_transcript" if p.suffix == ".txt" else "audio"})
        claim = {"claim_id": cid, "policy_id": policy_id,
                 "incident": {"date": incident_date, "type": incident_type, "description": description.strip()},
                 "estimated_amount_eur": declared_amount, "currency": currency, "attachments": atts,
                 "reported_by": "web", "third_party": third_party in ("1", "true", "on", "yes"),
                 "human_fields": {"vehicle_model": vehicle_model.strip(), "damaged_area": damaged_area.strip(),
                                  "quotation_date": quotation_date.strip(), "vehicle_plate": vehicle_plate.strip(),
                                  "insured_vehicle": insured_vehicle or None, "requested_reimbursement": req}}
        if run_async not in ("1", "true"):
            return _public(pipe().run(claim, d, annotate_dir=d / "annotated"))
        job = {"id": cid, "state": "queued", "progress": ["Dossier recu"], "result": None, "error": None,
               "started": time.time()}
        jobs[cid] = job

        def work():
            job["state"] = "running"
            try:
                res = pipe().run(claim, d, annotate_dir=d / "annotated",
                                 progress=lambda m: job["progress"].append(m))
                job["result"], job["state"] = _public(res), "done"
            except Exception as exc:  # noqa: BLE001 - surfaced to the UI, case state kept in DB
                job["error"], job["state"] = f"{type(exc).__name__}: {exc}", "error"
        job_pool.submit(work)
        return {"job_id": cid, "state": "queued"}

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: str):
        if not CLAIM_RE.match(job_id) or job_id not in jobs:
            raise HTTPException(404, "tache inconnue")
        j = jobs[job_id]
        return {"id": j["id"], "state": j["state"], "progress": j["progress"][-8:], "error": j["error"],
                "elapsed_s": round(time.time() - j["started"]), "result": j["result"] if j["state"] == "done" else None}

    @app.get("/api/models")
    def models_status():
        from vericlaim.doc_classifier import get_service as gs
        p = pipe()
        st = gs().status()
        from vericlaim import ocr, rfdetr_models
        from vericlaim.fraud_ml import get_model
        return {"document_classifier": {"available": st.get("available"), "detail": st.get("error", "ok")},
                **p.extractors.status(), "vision": get_analyzer().available(), "ocr": ocr.status(),
                "rfdetr": rfdetr_models.available(), "fraud_model": get_model().status(),
                "audio": __import__("vericlaim.audio", fromlist=["x"]).get_transcriber().status()}

    @app.post("/api/demo/{claim_id}")
    def demo(request: Request, claim_id: str, perturbation: str = "none"):
        limit(request, "demo", 20)
        claims = {c["claim_id"]: c for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text("utf-8"))}
        if claim_id not in claims:
            raise HTTPException(404, "cas inconnu")
        claim, base = claims[claim_id], SYNTHETIC_DIR
        if perturbation != "none":
            if perturbation not in perturb.PERTURBATIONS:
                raise HTTPException(400, "perturbation inconnue")
            claim, base = perturb.apply(claim, SYNTHETIC_DIR, perturbation, upload_dir / "_demo" / uuid.uuid4().hex)
        return _public(pipe().run(claim, base))

    @app.get("/api/perturbations")
    def perturbations():
        return perturb.PERTURBATIONS

    @app.get("/api/claims/{claim_id}")
    def get_claim(claim_id: str):
        if not CLAIM_RE.match(claim_id):
            raise HTTPException(400, "identifiant invalide")
        c = cases.get(claim_id)
        if not c:
            raise HTTPException(404, "dossier introuvable")
        return c

    @app.get("/api/claims/{claim_id}/annotated/{view}")
    def annotated(claim_id: str, view: str):
        if not CLAIM_RE.match(claim_id) or view not in VIEWS:
            raise HTTPException(400, "parametres invalides")
        folder = (upload_dir / claim_id / "annotated").resolve()
        if upload_dir.resolve() not in folder.parents:
            raise HTTPException(400, "chemin invalide")
        hits = sorted(folder.glob(f"{view}_*_annotated.jpg")) if folder.exists() else []
        if not hits:
            raise HTTPException(404, "pas d'image annotee")
        return FileResponse(hits[0], media_type="image/jpeg")

    @app.get("/api/claims/{claim_id}/report.pdf")
    def report_pdf(claim_id: str):
        if not CLAIM_RE.match(claim_id):
            raise HTTPException(400, "identifiant invalide")
        c = cases.get(claim_id)
        if not c or not c.get("result"):
            raise HTTPException(404, "dossier introuvable")
        from vericlaim.report_pdf import build
        stored = cases.report(claim_id)  # the PDF kept in the database
        if stored:
            return Response(stored, media_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="VeriClaim_{claim_id}.pdf"'})
        res = c["result"]
        folder = pipe().report_dir.resolve()
        p = Path(res.get("report_pdf") or "")
        if not (p.suffix == ".pdf" and p.exists() and folder in p.resolve().parents):
            p = build(res, folder / f"{claim_id}.pdf")
        cases.save_report(claim_id, p.read_bytes())
        return FileResponse(p, media_type="application/pdf", filename=f"VeriClaim_{claim_id}.pdf")

    # ----------------------------------------------------------------- dossier database (reviewer token)
    @app.get("/api/dossiers")
    def dossiers(q: str = "", x_reviewer_token: str | None = Header(None)):
        check_reviewer(x_reviewer_token)
        return {"stats": cases.stats() | {"db": "var/" + cases.path.name}, "dossiers": cases.list(q[:60])}

    @app.get("/api/dashboard")
    def dashboard(x_reviewer_token: str | None = Header(None)):
        check_reviewer(x_reviewer_token)
        return cases.dashboard()

    @app.get("/api/dossiers/{claim_id}")
    def dossier(claim_id: str, x_reviewer_token: str | None = Header(None)):
        check_reviewer(x_reviewer_token)
        if not CLAIM_RE.match(claim_id):
            raise HTTPException(400, "identifiant invalide")
        c = cases.get(claim_id)
        if not c:
            raise HTTPException(404, "dossier introuvable")
        res = c.get("result") or {}
        out = _public(res) if res.get("claim_id") else {"claim_id": claim_id, "status": c["status"]}
        out["has_report"] = bool(cases.report(claim_id)) or bool(res.get("decision"))
        return {"dossier": out, "files": cases.files(claim_id), "reviews": c["reviews"], "events": c["events"][-40:],
                "input": _input_view(claim_id)}

    @app.get("/api/dossiers/{claim_id}/files/{file_id}")
    def dossier_file(claim_id: str, file_id: int, x_reviewer_token: str | None = Header(None)):
        check_reviewer(x_reviewer_token)
        if not CLAIM_RE.match(claim_id):
            raise HTTPException(400, "identifiant invalide")
        got = cases.file_content(claim_id, file_id)
        if not got:
            raise HTTPException(404, "fichier introuvable")
        name, data = got
        from vericlaim.storage import MIME
        mt = MIME.get(Path(name).suffix.lower(), "application/octet-stream")
        disp = "inline" if mt.startswith(("image/", "application/pdf", "text/", "audio/")) and mt != "image/svg+xml" else "attachment"
        return Response(data, media_type=mt, headers={"Content-Disposition": f'{disp}; filename="{Path(name).name}"',
                                                      "X-Content-Type-Options": "nosniff"})

    def _input_view(claim_id: str) -> dict:
        import sqlite3 as _sq
        with _sq.connect(cases.path) as c:
            r = c.execute("SELECT input_json FROM cases WHERE claim_id=?", (claim_id,)).fetchone()
        claim = json.loads(r[0]) if r and r[0] else {}
        claim.pop("attachments", None)  # file system paths stay server-side
        return claim

    @app.get("/api/review/queue")
    def review_queue(x_reviewer_token: str | None = Header(None)):
        check_reviewer(x_reviewer_token)
        return cases.queue()

    @app.post("/api/review/{claim_id}")
    def review(claim_id: str, action: str = Form(...), note: str = Form(""), reviewer: str = Form("reviewer"),
               x_reviewer_token: str | None = Header(None)):
        check_reviewer(x_reviewer_token)
        if action not in ("approve_covered", "decline", "request_documents", "confirm_fraud_investigation",
                          "clear_fraud_flag"):
            raise HTTPException(400, "action inconnue")
        if not cases.get(claim_id):
            raise HTTPException(404, "dossier introuvable")
        cases.review(claim_id, reviewer[:60], action, note[:2000])
        return cases.get(claim_id)

    @app.get("/api/eval")
    def evaluation():
        p = ROOT / "results" / "eval" / "metrics.json"
        if not p.exists():
            raise HTTPException(404, "lancez python eval/run_eval.py")
        return json.loads(p.read_text("utf-8"))

    @app.get("/api/eval/report.pdf")
    def evaluation_pdf():
        p = ROOT / "results" / "eval" / "REPORT.pdf"
        if not p.exists():
            raise HTTPException(404, "lancez python eval/run_eval.py")
        return FileResponse(p, media_type="application/pdf", filename="VeriClaim-evaluation.pdf")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def _public(res: dict) -> dict:
    """Response for the UI: compact decision + store + specialist outputs (no file system paths)."""
    out = {"claim_id": res["claim_id"], "status": res["status"], "decision": compact_decision(res),
           "evidence_store": res.get("evidence_store"), "citation_check": res.get("citation_check"),
           "letter": res.get("letter"), "timings_ms": res.get("timings_ms"),
           "fraud_detail": (res.get("decision") or {}).get("fraud_detail"),
           "ingest": res.get("stages", {}).get("ingest"), "rag": res.get("stages", {}).get("contract_rag")}
    spec = res.get("stages", {}).get("specialists") or {}
    imgs = []
    for v in spec.get("images") or []:
        v = {k: val for k, val in v.items() if k != "annotated_path"} | {"has_annotated": bool(v.get("annotated_path"))}
        imgs.append(v)
    out["images"] = imgs
    out["documents"] = spec.get("documents")
    out["audio"] = spec.get("audio")
    out["verification"] = res.get("verification")
    out["has_report"] = bool(res.get("report_pdf"))
    out["regeneration"] = (res.get("decision") or {}).get("regeneration")
    out["cost_estimate"] = res.get("cost_estimate")
    out["cost_comparison"] = res.get("cost_comparison")
    out["reused_photos"] = res.get("reused_photos") or []
    return out


app = create_app()
