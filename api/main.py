"""FastAPI app: role views over the existing pipeline, local only (127.0.0.1), no telemetry.

Runtime state (gitignored `runtime/`, or `runtime_dir`): submitted claims in
`claims/<id>/` (a format-B claims.json, policies.json and attachments/), and the handler audit
log `audit_log.jsonl`. Pipeline runs go through `app/demo.py` (temporary output folder), so
nothing is ever written to data/ or results/.
"""

import json
import math
import os
import secrets
import sys
import threading
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from vericlaim import APP_NAME
from vericlaim.config import REPO_ROOT, RESULTS_DIR

sys.path.insert(0, str(REPO_ROOT / "app"))
import demo  # noqa: E402  (app/demo.py: catalog, run, blind proof, photo drawing)

from api import i18n  # noqa: E402
from api.chat import ChatStore, register_chat, transcript_record  # noqa: E402
from api.views import client_view, handler_view  # noqa: E402
from vericlaim import writer  # noqa: E402
from vericlaim.chat import voice  # noqa: E402
from vericlaim.chat.parse import UNKNOWN_POLICY, check_policy_text  # noqa: E402
from vericlaim.contract import load_contract  # noqa: E402
from vericlaim.intake import load_claim, parse_input_date  # noqa: E402

RUNTIME_DIR = REPO_ROOT / "runtime"
WEB_DIST = REPO_ROOT / "web" / "dist"
DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
POLICY_FILES = [REPO_ROOT / "data" / "synthetic-dataset" / "policies.json", demo.PHOTO_DIR / "policies.json"]

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILES = 6
PHOTO_TYPES = {".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n"}
QUOTE_TYPES = {".pdf", ".txt"}
INCIDENT_TYPES = {
    "collision": "Collision",
    "glass": "Broken glass",
    "theft": "Theft",
    "mechanical_failure": "Mechanical failure",
}
DECISIONS = Literal["covered", "not_covered", "undetermined"]
CONTENT_TYPES = {
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
}
WHO = "demo handler"


class RunRequest(BaseModel):
    """POST /api/run: a claim reference, degradation toggles and the optional LLM writer."""

    claim_ref: str
    degrade: dict[str, bool] = Field(default_factory=dict)
    llm: bool = False

    @field_validator("degrade")
    @classmethod
    def _known(cls, value: dict[str, bool]) -> dict[str, bool]:
        unknown = set(value) - set(demo.DEGRADATIONS)
        if unknown:
            raise ValueError(f"unknown degradation(s): {', '.join(sorted(unknown))}")
        return value


class BlindRequest(BaseModel):
    """POST /api/blind-proof."""

    claim_ref: str
    degrade: dict[str, bool] = Field(default_factory=dict)


class ActionRequest(BaseModel):
    """POST /api/claims/{id}/actions: every handler action needs a reason."""

    action: Literal["approve", "override", "request_documents"]
    new_decision: DECISIONS | None = None
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("a short reason is required")
        return value.strip()


class Runtime:
    """Submitted claims, cached pipeline results and the audit log of one server."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.claims_dir = self.root / "claims"
        self.audit_file = self.root / "audit_log.jsonl"
        self.claims_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.cache: dict[tuple[str, tuple[str, ...], bool], dict[str, Any]] = {}
        self.natural: dict[str, str] = {}

    # claims ------------------------------------------------------------------
    def submitted(self) -> list[demo.DemoClaim]:
        """Claims submitted through the web app (kept in runtime/claims/)."""
        out = []
        for folder in sorted(self.claims_dir.iterdir()):
            claims = folder / "claims.json"
            if folder.is_dir() and claims.is_file():
                out.append(demo.make_claim(folder.name, "Submitted", claims, folder.name))
        return out

    def get(self, ref: str) -> demo.DemoClaim:
        """Catalog or submitted claim; 404 if unknown."""
        for claim in [*demo.catalog(), *self.submitted()]:
            if claim.key == ref:
                return claim
        raise HTTPException(404, f"Unknown claim: {ref}")

    def run(self, ref: str, degrade: tuple[str, ...] = (), llm: bool = False) -> dict[str, Any]:
        """Pipeline result (cached per claim, degradations and writer switch)."""
        key = (ref, tuple(sorted(degrade)), llm)
        if key not in self.cache:
            claim = self.get(ref)
            with self.lock:  # one pipeline run at a time (the vision model is shared)
                result = demo.run_demo_claim(claim, key[1], llm)
            self.cache[key] = result
            if result.get("explanation_natural") and not degrade:
                self.natural[ref] = result["explanation_natural"]
        return self.cache[key]

    # audit log ---------------------------------------------------------------
    def audit(self, claim_id: str) -> list[dict[str, Any]]:
        """Actions on one claim, oldest first."""
        if not self.audit_file.is_file():
            return []
        rows = [json.loads(line) for line in self.audit_file.read_text(encoding="utf-8").splitlines() if line]
        return [r for r in rows if r.get("claim_id") == claim_id]

    def log(self, entry: dict[str, Any]) -> None:
        """Append one action (the pipeline outputs are never modified)."""
        with self.audit_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _public_result(result: dict[str, Any], ref: str) -> dict[str, Any]:
    """The technical result as JSON: attachment bytes replaced by URLs, plus validator data."""
    out = {k: v for k, v in result.items() if k != "attachments"}
    out["claim_ref"] = ref
    out["attachments"] = [
        {**{k: v for k, v in a.items() if k != "data"}, "url": f"/api/attachments/{ref}/{a['name']}"}
        for a in result.get("attachments", [])
    ]
    out["citation_support"] = demo.citation_support(result["store"], result["decision"])
    out["agents"] = [
        {"agent": a, "method": demo.agent_method(a, demo.agent_evidences(result["store"], a))}
        for a in ("form", "document", "image", "policy", "audio")
    ]
    out["fraud_thresholds"] = {"medium": demo.FRAUD_THRESHOLDS[0], "high": demo.FRAUD_THRESHOLDS[1]}
    return out


def ollama_reachable(timeout: float = 1.0) -> bool:
    """True when a local Ollama server answers (the audit page's "LLM (local)" writer needs it)."""
    url = (os.environ.get(writer.URL_ENV) or writer.DEFAULT_URL).rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=timeout) as resp:
            return resp.status == 200
    except (OSError, ValueError):
        return False


def _policies() -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for path in POLICY_FILES:
        if path.is_file():
            for p in json.loads(path.read_text(encoding="utf-8")):
                seen.setdefault(p["policy_id"], p)
    return list(seen.values())


def _policy_names() -> tuple[dict[str, dict[str, str]], dict[str, int]]:
    """The client's names of the policies for the chat: labels by language, display numbers."""
    pols = _policies()
    labels = {
        lang: {
            p["policy_id"]: i18n.policy_label(p["policy_id"], p.get("coverage"), lang, p.get("product"))
            for p in pols
        }
        for lang in i18n.LANGS
    }
    numbers = {p["policy_id"]: n for p in pols if (n := i18n.POLICY_NUMBERS.get(p["policy_id"]))}
    return labels, numbers


def _check_file(upload: UploadFile, data: bytes, allowed: str) -> str:
    """Validated lower-case extension of an upload; 413/415 with a friendly message otherwise."""
    name = upload.filename or ""
    ext = Path(name).suffix.lower()
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, f"{name} is larger than 10 MB.")
    if not data:
        raise HTTPException(415, f"{name} is empty.")
    if allowed == "photo":
        if ext not in PHOTO_TYPES or not data.startswith(PHOTO_TYPES[ext]):
            raise HTTPException(415, f"{name}: photos must be JPG or PNG images.")
    else:
        if ext not in QUOTE_TYPES:
            raise HTTPException(415, f"{name}: the repair quote must be a PDF or a text file.")
        if ext == ".pdf" and b"%PDF-" not in data[:1024]:
            raise HTTPException(415, f"{name} is not a valid PDF.")
        if ext == ".txt":
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise HTTPException(415, f"{name} is not a UTF-8 text file.") from exc
    return ".jpg" if ext == ".jpeg" else ext


def declaration_time(chat: Any, incident: date) -> str:
    """When the client declared the claim, in local time: the first message of the chat session when
    the claim was filed through the assistant, else now (the web submission). A voice statement's
    "hier" is read against this date. Never earlier than the incident date."""
    now = datetime.now().astimezone()
    first = chat.transcript[0].get("at") if chat is not None and chat.transcript else None
    try:
        started = datetime.fromisoformat(str(first)).astimezone() if first else None
    except ValueError:
        started = None
    when = started if started is not None and incident <= started.date() <= now.date() else now
    return when.isoformat(timespec="seconds")


def create_app(
    runtime_dir: Path | None = None, web_dist: Path | None = WEB_DIST, warm_vision: bool = False
) -> FastAPI:
    """Build the app; `runtime_dir` holds submissions and the audit log (tests use a temp folder)."""
    rt = Runtime(runtime_dir or RUNTIME_DIR)
    clauses = load_contract().as_dict()
    app = FastAPI(title=APP_NAME, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.runtime = rt
    app.add_middleware(
        CORSMiddleware, allow_origins=DEV_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"]
    )
    if warm_vision:
        app.state.vision = demo.vision.warm_up()
    chats = ChatStore(rt.root)
    register_chat(
        app, chats, lambda: [p["policy_id"] for p in _policies()], _check_file, policy_names=_policy_names
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "vision": getattr(app.state, "vision", None)}

    @app.get("/api/capabilities")
    def capabilities() -> dict[str, Any]:
        """Optional features of this server: voice=false hides every microphone control; the
        speech model and device in use (medium on a GPU, small on CPU) are shown on the evaluation page."""
        settings = voice.settings()
        return {
            "voice": voice.available(),
            "llm": writer.enabled_from_env(),
            "ollama": ollama_reachable(),
            "voice_model": settings["model"],
            "voice_device": settings["device"],
        }

    @app.get("/api/policies")
    def policies() -> list[dict[str, Any]]:
        """The demo policies with the client's names (FR and EN): display number, formula (the picker's
        groups, in FORMULA_ORDER then by number), what the formula covers and what each contract adds."""
        out = []
        for p in _policies():
            pid, coverage = p["policy_id"], p.get("coverage")
            start = date.fromisoformat(p["effective_from"]) if p.get("effective_from") else None
            formula = i18n.policy_formula(p.get("product"), coverage)
            out.append(
                {
                    **p,
                    "number": i18n.POLICY_NUMBERS.get(pid),
                    "formula": formula,
                    "formula_name": {
                        lang: i18n.FORMULAS[formula][lang] if formula else None for lang in i18n.LANGS
                    },
                    "name": {lang: i18n.policy_name(pid, lang) for lang in i18n.LANGS},
                    "label": {
                        lang: i18n.policy_label(pid, coverage, lang, p.get("product")) for lang in i18n.LANGS
                    },
                    "coverage_text": {lang: i18n.coverage_text(coverage, lang) for lang in i18n.LANGS},
                    "terms": {
                        lang: i18n.policy_terms(p.get("deductible_eur"), start, lang) for lang in i18n.LANGS
                    },
                    "description": {
                        lang: i18n.policy_description(coverage, p.get("deductible_eur"), start, lang)
                        for lang in i18n.LANGS
                    },
                }
            )
        rank = {f: i for i, f in enumerate(i18n.FORMULA_ORDER)}
        return sorted(
            out, key=lambda p: (rank.get(p["formula"], len(rank)), p["number"] or 999, p["policy_id"])
        )

    @app.get("/api/claims")
    def claims() -> list[dict[str, Any]]:
        out = []
        for c in [*demo.catalog(), *rt.submitted()]:
            item = {"claim_ref": c.key, "label": c.label, "title": c.title, "group": c.group}
            record = demo.raw_record(c.claims_path, c.claim_id) or {}
            incident = record.get("incident") or {}
            item["incident_date"] = incident.get("date")
            item["declared_amount_eur"] = record.get(
                "estimated_amount_eur", incident.get("estimated_amount_eur")
            )
            out.append(item)
        return out

    @app.get("/api/claims/queue")
    def queue() -> list[dict[str, Any]]:
        """Handler queue: every claim with its route and current status (runs the pipeline once each)."""
        rows = []
        for item in claims():
            result = rt.run(item["claim_ref"])
            d = result["decision"]
            audit = rt.audit(d["claim_id"])
            view = handler_view(result, clauses, audit)
            rows.append(
                {
                    **item,
                    "claim_id": d["claim_id"],
                    "decision": d["decision"],
                    "route": d["route"],
                    "eligible_amount_eur": d["eligible_amount_eur"],
                    "needs_human_decision": view["decision"]["needs_human_decision"],
                    "current": view["current"],
                    "incident_kind": view["summary"]["what"],
                }
            )
        return rows

    @app.post("/api/run")
    def run(req: RunRequest) -> dict[str, Any]:
        options = tuple(sorted(k for k, on in req.degrade.items() if on))
        out = _public_result(rt.run(req.claim_ref, options, req.llm), req.claim_ref)
        # Degradation tiles: what each one must do (eval/perturb.py), and whether this run did it.
        baseline = rt.run(req.claim_ref)["decision"] if options else out["decision"]
        expectations = demo.degradation_expectations(rt.get(req.claim_ref), baseline)
        out["degradation_basis"] = expectations.pop("basis")  # "label", or "pipeline" (submitted claim)
        out["degradation_expectations"] = expectations
        out["degradation_check"] = demo.degradation_check(expectations, options, out["decision"])
        # demo.degrade writes exactly one note per active degradation, in DEGRADATIONS order.
        active = [k for k in demo.DEGRADATIONS if k in options]
        out["degradation_notes"] = dict(zip(active, out["degradations"], strict=True))
        out["degradation_help"] = demo.DEGRADATION_HELP
        out["degradation_labels"] = demo.DEGRADATIONS
        return out

    @app.get("/api/claims/{ref}/client-view")
    def client(ref: str, lang: Literal["en", "fr"] = "en") -> dict[str, Any]:
        result = rt.run(ref)
        return client_view(result, clauses, rt.audit(result["decision"]["claim_id"]), lang=lang)

    @app.get("/api/claims/{ref}/handler-view")
    def handler(ref: str) -> dict[str, Any]:
        result = rt.run(ref)
        claim_id = result["decision"]["claim_id"]
        view = handler_view(result, clauses, rt.audit(claim_id), natural=rt.natural.get(ref))
        view["claim_ref"] = ref
        chat_file = rt.claims_dir / ref / "chat_transcript.json"
        chat = json.loads(chat_file.read_text(encoding="utf-8")) if chat_file.is_file() else None
        view["channel"] = "assistant" if chat else ("form" if (rt.claims_dir / ref).is_dir() else None)
        view["chat"] = chat
        view["attachments"] = _public_result(result, ref)["attachments"]
        return view

    @app.post("/api/claims/{ref}/actions")
    def action(ref: str, req: ActionRequest) -> dict[str, Any]:
        if req.action == "override" and req.new_decision is None:
            raise HTTPException(422, "An override needs the new decision.")
        result = rt.run(ref)
        d = result["decision"]
        audit = rt.audit(d["claim_id"])
        previous = audit[-1]["new_decision"] if audit and audit[-1].get("new_decision") else d["decision"]
        new = {"approve": d["decision"], "override": req.new_decision, "request_documents": "undetermined"}
        entry = {
            "claim_id": d["claim_id"],
            "claim_ref": ref,
            "who": WHO,
            "when": datetime.now(UTC).isoformat(timespec="seconds"),
            "action": req.action,
            "previous_decision": previous,
            "pipeline_decision": {"decision": d["decision"], "route": d["route"]},
            "new_decision": new[req.action],
            "reason": req.reason,
        }
        rt.log(entry)
        return entry

    @app.post("/api/submit")
    async def submit(
        policy_id: str = Form(...),
        incident_date: str = Form(...),
        incident_type: str = Form(...),
        description: str = Form(...),
        declared_amount: float = Form(...),
        photos: Annotated[list[UploadFile] | None, File()] = None,
        estimate: Annotated[list[UploadFile] | None, File()] = None,
        audio: Annotated[UploadFile | None, File()] = None,
        chat_session_id: str | None = Form(None),
    ) -> dict[str, Any]:
        chat = chats.get(chat_session_id, [p["policy_id"] for p in _policies()]) if chat_session_id else None
        policy = next((p for p in _policies() if p["policy_id"] == policy_id), None)
        if policy is None:
            # "I don't know my number / other policy", or a number that is not in the list: the claim
            # is filed without a policy, so the pipeline cannot check the period (R3, C-01) and a
            # claims handler finds the policy. A typed number is kept for the handler when it looks
            # like one; anything else is dropped.
            typed = policy_id.strip()
            policy_id = "" if typed.lower() == UNKNOWN_POLICY else check_policy_text(typed) or ""
        when = parse_input_date(incident_date)
        if when is None:
            raise HTTPException(422, "Enter the incident date as a valid date.")
        if when > date.today():
            raise HTTPException(422, "The incident date cannot be in the future.")
        if incident_type not in INCIDENT_TYPES:
            raise HTTPException(422, "Choose what happened from the list.")
        if not description.strip() or len(description) > 2000:
            raise HTTPException(422, "Describe what happened in up to 2000 characters.")
        if not math.isfinite(declared_amount) or not 0 < declared_amount <= 1_000_000:
            raise HTTPException(422, "Enter the amount you are claiming, between 1 and 1 000 000 EUR.")
        photos, estimate = photos or [], estimate or []
        files = [f for f in photos if f.filename] + [f for f in estimate if f.filename]
        if len(files) > MAX_FILES:
            raise HTTPException(413, f"You can send up to {MAX_FILES} files.")
        if len([f for f in estimate if f.filename]) > 1:
            raise HTTPException(422, "Send one repair quote.")
        checked: list[tuple[str, bytes]] = []
        for i, upload in enumerate(f for f in photos if f.filename):
            data = await upload.read(MAX_FILE_BYTES + 1)
            checked.append((f"photo-{i + 1}{_check_file(upload, data, 'photo')}", data))
        for upload in (f for f in estimate if f.filename):
            data = await upload.read(MAX_FILE_BYTES + 1)
            checked.append((f"repair-quote{_check_file(upload, data, 'quote')}", data))
        if audio is not None and audio.filename:  # optional voice statement, kept only in the claim folder
            data = await audio.read(voice.MAX_BYTES + 1)
            if problem := voice.audio_type_error(audio.filename, data):
                raise HTTPException(415, problem)
            ext = Path(audio.filename).suffix.lower()
            checked.append((f"voice-statement{'.m4a' if ext == '.mp4' else ext}", data))

        claim_id = f"WEB-{datetime.now(UTC):%Y%m%d}-{secrets.token_hex(3).upper()}"
        folder = rt.claims_dir / claim_id
        (folder / "attachments").mkdir(parents=True)
        for name, data in checked:  # generated names only: the client's file names are never used as paths
            (folder / "attachments" / name).write_bytes(data)
        record = {
            "claim_id": claim_id,
            "policy_id": policy_id,
            "declared_at": declaration_time(chat, when),
            "incident": {"date": when.isoformat(), "type": incident_type, "description": description.strip()},
            "estimated_amount_eur": declared_amount,
            "attachments": [f"attachments/{name}" for name, _ in checked],
            "reported_by": "policyholder (demo data)",
        }
        (folder / "claims.json").write_text(
            json.dumps([record], indent=2, ensure_ascii=False), encoding="utf-8"
        )
        policies_json = json.dumps([policy] if policy else [], indent=2)  # [] when the policy is unknown
        (folder / "policies.json").write_text(policies_json, encoding="utf-8")
        if chat is not None:  # filed through the assistant: keep the conversation for the handler
            record_chat = transcript_record(chat, datetime.now(UTC).isoformat(timespec="seconds"))
            (folder / "chat_transcript.json").write_text(
                json.dumps(record_chat, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            chats.close(chat)
        result = rt.run(claim_id)
        return {
            "submission_id": claim_id,
            "claim_ref": claim_id,
            "status": client_view(result, clauses)["status"],
        }

    @app.get("/api/attachments/{ref}/{name}")
    def attachment(ref: str, name: str) -> Response:
        claim = rt.get(ref)
        loaded = load_claim(claim.claims_path, claim_id=claim.claim_id)  # F3 path rules apply
        if loaded.claim is None:
            raise HTTPException(404, "Attachment not found.")
        match = next((a for a in loaded.claim.attachments if a.path.name == name and a.exists), None)
        if match is None or "/" in name or "\\" in name or ".." in name:
            raise HTTPException(404, "Attachment not found.")
        suffix = match.path.suffix.lower()
        if suffix in {".jpg", ".jpeg", ".png"}:
            # Raster photos are only ever shown blurred (plate stamp) and annotated.
            detections = []
            for ev in rt.run(ref)["store"]["evidences"]:
                if ev["source_type"] == "image" and str(ev.get("source_ref", "")).split("#")[0] == name:
                    detections = ev["attributes"].get("detections") or []
            return Response(
                demo.draw_detections(match.path.read_bytes(), detections), media_type="image/jpeg"
            )
        headers = {
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
        }
        return Response(
            match.path.read_bytes(),
            media_type=CONTENT_TYPES.get(suffix, "application/octet-stream"),
            headers=headers,
        )

    @app.get("/api/demo-photo")
    def demo_photo() -> Response:
        """A demo photo for the claim wizard: PHO-001's VehiDE photo, stamp blurred, no boxes.

        404 when the VehiDE images are not on this machine (they are never committed).
        """
        claim = rt.get("PHO-001")
        loaded = load_claim(claim.claims_path, claim_id=claim.claim_id)
        photo = next(
            (
                a.path
                for a in (loaded.claim.attachments if loaded.claim else [])
                if a.exists and a.path.suffix.lower() in {".jpg", ".jpeg", ".png"}
            ),
            None,
        )
        if photo is None:
            raise HTTPException(404, "The demo photo needs the VehiDE images (see data/vehide/README.md).")
        return Response(demo.draw_detections(photo.read_bytes(), []), media_type="image/jpeg")

    @app.post("/api/blind-proof")
    def blind(req: BlindRequest) -> dict[str, Any]:
        options = tuple(k for k, on in req.degrade.items() if on)
        result = rt.run(req.claim_ref, options)
        return demo.blind_arbiter_proof(result["store"], result["decision"])

    @app.get("/api/metrics")
    def metrics() -> dict[str, Any]:
        def load(path: Path) -> Any:
            return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

        m = load(RESULTS_DIR / "metrics.json") or {}
        if isinstance(m.get("perturbations"), dict):
            m["perturbations"] = {k: v for k, v in m["perturbations"].items() if k != "cases"}
        return {
            "metrics": m,
            "model_comparison": load(RESULTS_DIR / "vision" / "model_comparison.json"),
            "vision_test": load(RESULTS_DIR / "vision" / "test_metrics.json"),
            "llm_writer": load(RESULTS_DIR / "llm_writer_metrics.json"),
            "synthetic": load(RESULTS_DIR / "synthetic_results.json"),
            "audio": load(RESULTS_DIR / "audio" / "metrics.json"),
        }

    @app.exception_handler(HTTPException)
    def http_error(_: Any, exc: HTTPException) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    if web_dist is not None and (web_dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
    else:

        @app.get("/", response_class=HTMLResponse)
        def not_built() -> str:
            return (
                f"<!doctype html><title>{APP_NAME}</title><p>The web front-end is not built. Run "
                "<code>npm ci && npm run build</code> in <code>web/</code>, or use the API at "
                "<a href='/api/docs'>/api/docs</a>.</p>"
            )

    return app
