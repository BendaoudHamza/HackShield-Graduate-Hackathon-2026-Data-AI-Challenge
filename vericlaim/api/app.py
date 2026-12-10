"""Serve local pipeline artifacts and run the synthetic review demonstrations."""

from __future__ import annotations

import base64
import binascii
import io
import json
import os
import re
import shutil
from dataclasses import asdict, replace
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock
from time import perf_counter
from typing import Annotated, Any, Literal
from xml.etree import ElementTree as ET

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, model_validator

from vericlaim import __version__
from vericlaim.adjudicator import check_decision
from vericlaim.agents.document import TextExtractionError, extract_text
from vericlaim.agents.estimate import parse_estimate
from vericlaim.citations import SUPPORT_RULES
from vericlaim.config import DATA_DIR, REPO_ROOT, Settings, get_settings
from vericlaim.contract.clauses import load_contract
from vericlaim.intake.attachments import _content_matches, check_attachment, resolve_reference
from vericlaim.intake.loader import DEFAULT_POLICIES_PATH, RawClaim, load_claim_file, load_policies
from vericlaim.models.claim import Claim
from vericlaim.models.decision import ErrorState
from vericlaim.models.intake import AttachmentKind, AttachmentStatus
from vericlaim.models.processing import (
    DecisionStatus, ProcessingIssue, ProcessingResult, ProcessingStatus, StepStatus,
)
from vericlaim.pipeline.orchestrator import STEP_CITATIONS, Orchestrator
from vericlaim.pipeline.output import DECISION_FILE, REJECTED_DECISION_FILE, RESULT_FILE, STORE_FILE, save_result

CLAIM_ID = re.compile(r"[A-Za-z0-9._-]+")
CHART_FILENAME = re.compile(r"[a-z0-9_-]+\.png")
UI_FILE = Path(__file__).parent / "ui" / "index.html"
REVIEW_FILE = "review.json"
PERTURBATION_FILE = "perturbation.json"
LETTER_FILE = "letter.md"
UPLOAD_EXTENSIONS = {".png", ".jpg", ".jpeg", ".svg"}
UPLOAD_MAX_BYTES = 5 * 1024 * 1024
UPLOAD_MAX_BASE64 = (UPLOAD_MAX_BYTES + 2) // 3 * 4 + 256  # room for a data: URI prefix
UPLOAD_MAX_BODY_BYTES = UPLOAD_MAX_BASE64 + 4096
_SVG_NAMESPACE = "http://www.w3.org/2000/svg"
SANDBOX = "_perturbed"
MEDIA_TYPES = {
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
PORTAL_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; frame-src 'self'; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
ATTACHMENT_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}
DESCRIPTIONS = {
    "reset": "Restored the original claim and attachments.",
    "backdated_pdf": "Replaced the repair estimate with a PDF dated before the incident.",
    "image_swap": "Replaced the damage photo with a different vehicle view.",
    "corrupt_pdf": "Replaced the repair estimate with a truncated PDF.",
    "fake_citation": "Added a fabricated evidence ID to the decision.",
    "irrelevant_citation": "Added an existing evidence ID that does not support the statement.",
    "uploaded_photo": "Replaced the damage photo with a photo uploaded in the portal.",
}
IMAGE_MODES = {"image_swap", "uploaded_photo"}
ATTACHMENT_MODES = {"backdated_pdf", "corrupt_pdf", *IMAGE_MODES}
OUTPUT_FILES = (STORE_FILE, DECISION_FILE, REJECTED_DECISION_FILE, RESULT_FILE, PERTURBATION_FILE, LETTER_FILE)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["confirm", "override", "request_document"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    reviewer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = "adjuster"
    override_decision: Literal["covered", "not_covered", "undetermined"] | None = None

    @model_validator(mode="after")
    def validate_override(self) -> ReviewRequest:
        if (self.action == "override") != (self.override_decision is not None):
            raise ValueError("Provide override_decision only when the action is override.")
        return self


class PerturbRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    mode: Literal["reset", "backdated_pdf", "image_swap", "corrupt_pdf", "fake_citation", "irrelevant_citation"]


class UploadPhotoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    content_base64: Annotated[str, StringConstraints(min_length=1, max_length=UPLOAD_MAX_BASE64)]

    @model_validator(mode="after")
    def validate_extension(self) -> UploadPhotoRequest:
        if Path(self.filename).suffix.lower() not in UPLOAD_EXTENSIONS:
            raise ValueError(f"The photo must be one of {', '.join(sorted(UPLOAD_EXTENSIONS))}.")
        return self


def _decode_upload(request: UploadPhotoRequest) -> tuple[str, bytes]:
    """Return a safe file name and the checked bytes of an uploaded photo."""
    encoded = request.content_base64.strip()
    if encoded.startswith("data:") and "," in encoded:
        encoded = encoded.split(",", 1)[1]
    try:
        content = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "The photo is not valid base64") from exc
    if not content:
        raise HTTPException(400, "The photo is empty")
    if len(content) > UPLOAD_MAX_BYTES:
        raise HTTPException(400, "The photo is larger than 5 MB")
    extension = Path(request.filename).suffix.lower()
    if not _content_matches(extension, content[:4096]):
        raise HTTPException(400, f"The content does not look like a {extension} file")
    if extension == ".svg":
        try:
            root = ET.fromstring(content)
        except ET.ParseError as exc:
            raise HTTPException(400, "The SVG upload is not well-formed XML") from exc
        if root.tag not in ("svg", f"{{{_SVG_NAMESPACE}}}svg"):
            raise HTTPException(400, "The SVG upload must have an <svg> root element")
    else:
        try:
            with Image.open(io.BytesIO(content)) as image:
                expected_format = "PNG" if extension == ".png" else "JPEG"
                if image.format != expected_format:
                    raise HTTPException(400, f"The content does not match a valid {extension} image")
                image.verify()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise HTTPException(400, f"The content is not a valid {extension} image") from exc
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(Path(request.filename).name).stem).strip(".-_")[:60]
    return f"uploaded-{stem or 'photo'}{extension}", content


async def _read_upload_request(request: Request) -> UploadPhotoRequest:
    """Bound the raw HTTP body size before buffering and parsing JSON."""
    header = request.headers.get("content-length")
    if header is not None:
        try:
            if int(header) > UPLOAD_MAX_BODY_BYTES:
                raise HTTPException(413, "The upload request body is too large")
        except ValueError:
            pass
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > UPLOAD_MAX_BODY_BYTES:
            raise HTTPException(413, "The upload request body is too large")
        chunks.append(chunk)
    try:
        payload = json.loads(b"".join(chunks))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(422, "The upload request body must be valid JSON") from exc
    try:
        return UploadPhotoRequest.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(422, json.loads(exc.json())) from exc


def _valid_claim_id(value: Any) -> bool:
    return isinstance(value, str) and value != "." and ".." not in value and CLAIM_ID.fullmatch(value) is not None


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_artifact(directory: Path, filename: str) -> dict | None:
    path = directory / filename
    if path.is_symlink():
        raise HTTPException(404, "Run artifact unavailable")
    return _read_json(path) if path.is_file() else None


def _read_text_artifact(directory: Path, filename: str) -> str | None:
    path = directory / filename
    if path.is_symlink():
        raise HTTPException(404, "Run artifact unavailable")
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _write_json(path: Path, record: dict) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(record, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _attachment_path(path: str, raw: RawClaim, directory: Path, mode: str | None) -> Path | None:
    if mode in ATTACHMENT_MODES:
        sandbox = directory / SANDBOX
        if sandbox.is_symlink():
            return None
        return resolve_reference(path, directory, sandbox)
    return resolve_reference(path, raw.base_dir, DATA_DIR)


def _is_estimate(path: Path, settings: Settings) -> bool:
    try:
        return parse_estimate(extract_text(path, settings).text).is_estimate
    except TextExtractionError:
        return "estimate" in path.stem.lower() or "devis" in path.stem.lower()


def _prepare_attachments(
    raw: RawClaim, stage: Path, mode: str, settings: Settings, upload: tuple[str, bytes] | None = None,
) -> dict:
    try:
        claim = Claim.model_validate(raw.data)
    except ValidationError as exc:
        raise HTTPException(409, "Attachment demonstrations require a valid claim form") from exc
    sandbox = stage / SANDBOX
    sandbox.mkdir(mode=0o700)
    os.chmod(sandbox, 0o700)
    attachments = []
    image_replaced = False
    used_names = {"repair-estimate.pdf"} if mode not in IMAGE_MODES else set()
    if mode == "uploaded_photo":
        if upload is None:
            raise HTTPException(422, "An uploaded photo is required")
        upload_name, content = upload
        upload_path = sandbox / upload_name
        upload_path.write_bytes(content)
        os.chmod(upload_path, 0o600)
        used_names.add(upload_name)
    for attachment in claim.attachments:
        check = check_attachment(attachment, base_dir=raw.base_dir, allowed_root=DATA_DIR)
        if check.status != AttachmentStatus.OK or check.resolved_path is None:
            continue
        source = check.resolved_path
        if mode not in IMAGE_MODES and check.kind == AttachmentKind.DOCUMENT and _is_estimate(source, settings):
            continue
        if mode == "uploaded_photo" and check.kind == AttachmentKind.IMAGE and not image_replaced:
            attachments.append(f"{SANDBOX}/{upload_name}")
            image_replaced = True
            continue
        if mode == "image_swap" and check.kind == AttachmentKind.IMAGE and not image_replaced:
            name = "damage-left-side.svg" if source.name == "damage-front-bumper.svg" else "damage-front-bumper.svg"
            source = DATA_DIR / "sample-claim" / name
            image_replaced = True
        filename = source.name
        suffix = 1
        while filename in used_names:
            suffix += 1
            filename = f"{source.stem}-{suffix}{source.suffix}"
        shutil.copyfile(source, sandbox / filename)
        used_names.add(filename)
        attachments.append(f"{SANDBOX}/{filename}")
    if mode == "image_swap" and not image_replaced:
        raise HTTPException(409, "There is no usable photo to swap")
    if mode == "uploaded_photo" and not image_replaced:
        attachments.insert(0, f"{SANDBOX}/{upload_name}")
    if mode in {"backdated_pdf", "corrupt_pdf"}:
        estimate = sandbox / "repair-estimate.pdf"
        if mode == "backdated_pdf":
            shutil.copyfile(DATA_DIR / "team-fixtures" / "repair-estimate-backdated.pdf", estimate)
        else:
            estimate.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R")
        attachments.append(f"{SANDBOX}/{estimate.name}")
    return {**raw.data, "attachments": attachments}


def _install_run(stage: Path, directory: Path, backup: Path) -> None:
    """Replace the active artifacts while the app holds the run lock."""
    directory.mkdir(exist_ok=True)
    backup.mkdir()
    moved = []
    installed = []
    try:
        for filename in (SANDBOX, *OUTPUT_FILES):
            current = directory / filename
            if current.exists() or current.is_symlink():
                current.replace(backup / filename)
                moved.append(filename)
            staged = stage / filename
            if staged.exists():
                staged.replace(current)
                installed.append(filename)
    except OSError:
        for filename in installed:
            (directory / filename).replace(stage / filename)
        for filename in moved:
            (backup / filename).replace(directory / filename)
        raise


def _reject_tampered_decision(result: ProcessingResult, mode: str, clauses: list[str]) -> None:
    if result.decision is None or result.evidence_store is None:
        raise HTTPException(409, "Citation demonstrations require a validated decision")
    decision = result.decision.model_copy(deep=True)
    store = result.evidence_store
    if mode == "fake_citation":
        decision.citations.append("ev-fake-999")
    elif not decision.reasoning:
        raise HTTPException(409, "Citation demonstrations require at least one reasoning statement")
    else:
        first = decision.reasoning[0]
        rule = SUPPORT_RULES[first.kind]
        evidence = next(
            (item.evidence_id for item in store.evidences
             if item.evidence_id not in first.cites and not rule.relevant(item.evidence_id, store)),
            None,
        )
        if evidence is None:
            raise HTTPException(409, "No irrelevant evidence is available for the first statement")
        first.cites.append(evidence)
        if evidence not in decision.citations:
            decision.citations.append(evidence)
    start = perf_counter()
    outcome = check_decision(decision, store, clauses)
    if outcome.rejected is None:
        raise HTTPException(409, "The tampered decision passed citation validation")
    result.decision = None
    result.rejected_decision = outcome.rejected
    result.decision_status = DecisionStatus.CITATION_INVALID
    if result.processing_status == ProcessingStatus.COMPLETED:
        result.processing_status = ProcessingStatus.PARTIAL  # Match the orchestrator: a failed step is partial.
    result.error_states.append(ErrorState.CITATION_INVALID)
    message = "; ".join(problem.message for problem in outcome.report.problems)
    step = result.step(STEP_CITATIONS)
    if step is not None:
        step.status = StepStatus.FAILED
        step.duration_ms = round((perf_counter() - start) * 1000, 3)
        step.message = message
    result.errors.append(ProcessingIssue(source=STEP_CITATIONS, code=ErrorState.CITATION_INVALID, message=message))


def create_app(
    *,
    runs_dir: Path | None = None,
    metrics_path: Path | None = None,
    charts_dir: Path | None = None,
    claims_path: Path | None = None,
    policies_path: Path | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Build a portal with independent configuration and a lazy offline pipeline."""
    settings = settings or get_settings()
    vision = bool(settings.vision_model)  # An explicitly configured vision model is the only network call allowed.
    settings = replace(
        settings, llm_model=None, embedding_model=None, vision_model=settings.vision_model if vision else None,
        llm_api_key=settings.llm_api_key if vision else None, llm_base_url=settings.llm_base_url if vision else None,
    )
    runs_dir = Path(runs_dir or settings.runs_dir).resolve()
    if runs_dir.is_relative_to(DATA_DIR):
        raise ValueError("The run directory must be outside the data directory")
    metrics_path = Path(metrics_path or REPO_ROOT / "results" / "metrics.json")
    charts_dir = Path(charts_dir or REPO_ROOT / "results" / "charts").resolve()
    claims_path = Path(claims_path or DATA_DIR / "synthetic-dataset" / "claims.json")
    policies_path = Path(policies_path or DEFAULT_POLICIES_PATH)
    lock = Lock()

    @lru_cache(maxsize=1)
    def configured_claims() -> dict[str, RawClaim]:
        return {
            raw.data["claim_id"]: raw
            for raw in load_claim_file(claims_path)
            if isinstance(raw.data, dict) and _valid_claim_id(raw.data.get("claim_id"))
        }

    @lru_cache(maxsize=1)
    def policies():
        return load_policies(policies_path)

    @lru_cache(maxsize=1)
    def contract_clauses() -> dict:
        return {clause.clause_id: asdict(clause) for clause in load_contract()}

    def find_claim(claim_id: str) -> tuple[RawClaim, Path]:
        if not _valid_claim_id(claim_id) or (raw := configured_claims().get(claim_id)) is None:
            raise HTTPException(404, "Claim not found")
        directory = runs_dir / claim_id
        if (directory.resolve() != directory or directory.is_relative_to(DATA_DIR)
                or DATA_DIR.is_relative_to(directory)):
            raise HTTPException(404, "Claim directory unavailable")
        return raw, directory

    def run_claim(raw: RawClaim, directory: Path, mode: str = "reset", upload: tuple[str, bytes] | None = None) -> None:
        runs_dir.mkdir(parents=True, exist_ok=True)
        sandbox = directory / SANDBOX
        if sandbox.is_symlink() or (sandbox.exists() and not sandbox.is_dir()):
            raise HTTPException(409, "Perturbation directory unavailable")
        with TemporaryDirectory(prefix=".vericlaim-", dir=runs_dir) as temporary:
            workspace = Path(temporary)
            stage = workspace / "outputs" / directory.name
            stage.mkdir(parents=True)
            modified = mode in ATTACHMENT_MODES
            data = _prepare_attachments(raw, stage, mode, settings, upload) if modified else raw.data
            pipeline = Orchestrator.full(
                policies=policies(), settings=settings, allowed_root=stage / SANDBOX if modified else DATA_DIR,
            )
            result = pipeline.process_claim(data, base_dir=stage if modified else raw.base_dir, source_ref=raw.source_ref)
            if mode in {"fake_citation", "irrelevant_citation"}:
                _reject_tampered_decision(result, mode, list(contract_clauses()))
            save_result(result, stage.parent, dir_name=stage.name)
            if mode != "reset":
                record = {"mode": mode, "description": DESCRIPTIONS[mode]}
                if upload is not None:
                    record["filename"] = upload[0]
                _write_json(stage / PERTURBATION_FILE, record)
            _install_run(stage, directory, workspace / "previous")

    def read_run(raw: RawClaim, directory: Path) -> dict:
        result = _read_artifact(directory, RESULT_FILE)
        if result is None:
            run_claim(raw, directory)
            result = _read_artifact(directory, RESULT_FILE)
        perturbation = _read_artifact(directory, PERTURBATION_FILE)
        decision = _read_artifact(directory, DECISION_FILE)
        if decision is not None:
            decision.setdefault("eligible_amount_eur", None)
        return {
            "claim": raw.data,
            "result": result,
            "decision": decision,
            "rejected_decision": _read_artifact(directory, REJECTED_DECISION_FILE),
            "review": _read_artifact(directory, REVIEW_FILE),
            "perturbation": perturbation,
            "perturbation_mode": perturbation["mode"] if perturbation else None,
        }

    def detail(raw: RawClaim, directory: Path) -> dict:
        run = read_run(raw, directory)
        return {
            **run,
            "evidence_store": _read_artifact(directory, STORE_FILE),
            "letter": _read_text_artifact(directory, LETTER_FILE),
            "clauses": contract_clauses(),
            "attachments": [
                {**item, "index": index, "filename": Path(item["path"]).name,
                 "url": f"/claims/{directory.name}/attachments/{index}"}
                for index, item in enumerate(run["result"].get("attachments", []))
            ],
        }

    api = FastAPI(title="VeriClaim", version=__version__, docs_url=None, redoc_url=None)

    @api.get("/", response_class=HTMLResponse)
    def portal() -> HTMLResponse:
        return HTMLResponse(UI_FILE.read_text(encoding="utf-8"), headers=PORTAL_HEADERS)

    @api.get("/health")
    def health() -> dict:
        return {
            "status": "ok", "version": __version__, "offline": settings.vision_model is None,
            "claims_loaded": len(configured_claims()), "metrics_available": metrics_path.is_file(),
            "vision_model": settings.vision_model,
        }

    @api.get("/claims")
    def list_claims() -> dict:
        summaries = []
        with lock:
            for claim_id in configured_claims():
                raw, directory = find_claim(claim_id)
                run = read_run(raw, directory)
                claim, result = raw.data, run["result"]
                incident = claim.get("incident")
                incident = incident if isinstance(incident, dict) else {}
                policy = claim.get("policy")
                policy = policy if isinstance(policy, dict) else {}
                decision, review = run["decision"] or {}, run["review"]
                summaries.append({
                    "claim_id": claim_id,
                    "policy_id": claim.get("policy_id", policy.get("policy_id")),
                    "incident_date": incident.get("date"),
                    "incident_type": incident.get("type"),
                    "declared_amount_eur": claim.get("estimated_amount_eur", incident.get("estimated_amount_eur")),
                    "processing_status": result["processing_status"],
                    "decision_status": result["decision_status"],
                    **{field: decision.get(field) for field in (
                        "decision", "outcome", "route", "fraud_risk", "fraud_score", "eligible_amount_eur",
                        "needs_human_review",
                    )},
                    "error_states": result["error_states"],
                    "has_review": review is not None,
                    "review_action": review["action"] if review else None,
                    "perturbation_mode": run["perturbation_mode"],
                })
        return {"claims": summaries}

    @api.get("/claims/{claim_id}")
    def get_claim(claim_id: str) -> dict:
        with lock:
            return detail(*find_claim(claim_id))

    @api.get("/claims/{claim_id}/attachments/{index}")
    def attachment(claim_id: str, index: int) -> Response:
        with lock:
            raw, directory = find_claim(claim_id)
            run = read_run(raw, directory)
            attachments = run["result"].get("attachments", [])
            if not 0 <= index < len(attachments) or attachments[index]["status"] != AttachmentStatus.OK:
                raise HTTPException(404, "Attachment not found")
            ref = attachments[index]["path"]
            path = _attachment_path(ref, raw, directory, run["perturbation_mode"])
            media_type = MEDIA_TYPES.get(Path(ref).suffix.lower())
            if path is None or not path.is_file() or media_type is None:
                raise HTTPException(404, "Attachment not found")
            headers = dict(ATTACHMENT_HEADERS)
            if media_type == "image/svg+xml":
                headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
            return Response(path.read_bytes(), media_type=media_type, headers=headers)

    @api.post("/claims/{claim_id}/review")
    def review_claim(claim_id: str, request: ReviewRequest) -> dict:
        with lock:
            raw, directory = find_claim(claim_id)
            run = read_run(raw, directory)
            record = {
                "claim_id": claim_id,
                **request.model_dump(),
                "reviewed_at": datetime.now(UTC).isoformat(),
                "decision_snapshot": {
                    "decision_status": run["result"]["decision_status"],
                    "decision": run["decision"],
                    "rejected_decision": run["rejected_decision"],
                },
            }
            _write_json(directory / REVIEW_FILE, record)
            return record

    @api.post("/claims/{claim_id}/perturb")
    def perturb_claim(claim_id: str, request: PerturbRequest) -> dict:
        with lock:
            raw, directory = find_claim(claim_id)
            run_claim(raw, directory, request.mode)
            return detail(raw, directory)

    @api.post("/claims/{claim_id}/upload-photo")
    async def upload_photo(claim_id: str, request: Request) -> dict:
        upload = _decode_upload(await _read_upload_request(request))
        with lock:
            raw, directory = find_claim(claim_id)
            run_claim(raw, directory, "uploaded_photo", upload)
            return detail(raw, directory)

    @api.get("/metrics")
    def metrics() -> Any:
        if not metrics_path.is_file():
            raise HTTPException(404, "Metrics not available")
        return _read_json(metrics_path)

    @api.get("/metrics/charts/{filename}", response_class=FileResponse)
    def chart(filename: str) -> FileResponse:
        if not CHART_FILENAME.fullmatch(filename):
            raise HTTPException(404, "Chart not found")
        path = (charts_dir / filename).resolve()
        if not path.is_relative_to(charts_dir) or not path.is_file():
            raise HTTPException(404, "Chart not found")
        return FileResponse(path, media_type="image/png")

    return api


app = create_app()
