"""FastAPI for the customer portal (step 1: intake + validation).

Run from backend/:  uv run uvicorn vericlaim.api:app --reload
"""

from __future__ import annotations

import hmac
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Annotated, Any

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from vericlaim.admin_api import router as admin_router
from vericlaim.auth import StaffDep, seed_demo_users
from vericlaim.auth import router as auth_router
from vericlaim.clauses import load_default_contract
from vericlaim.config import get_settings
from vericlaim.db import (
    AttachmentFileRow,
    ClaimEventRow,
    ClaimRow,
    DecisionRow,
    DocumentExtractionRow,
    get_session,
    init_db,
    new_session,
)
from vericlaim.documents import warm_up_in_background
from vericlaim.evidence import Evidence
from vericlaim.evidence_store import load_evidences, load_runs
from vericlaim.intake import COVERAGE_FOR_TYPE, FileCheck, IncidentType, check_file, validate_claim
from vericlaim.notify import deliver, queue_confirmation
from vericlaim.orchestrator import run_after_submit
from vericlaim.reviews import reviews_of
from vericlaim.store import load_policies, save_claim, save_claim_file, seed_policies

SessionDep = Annotated[Session, Depends(get_session)]

@asynccontextmanager
async def lifespan(_: FastAPI):
    """Runs once when the server starts: create the tables if needed, load policies.json if the policies table
    is empty and the general conditions if they are not stored yet, and start loading the document model in the
    background (so the first claim is not slow).
    """
    settings = get_settings()
    init_db()
    with new_session() as session:
        if not load_policies(session):
            seed_policies(session, settings.dataset_dir / "policies.json")
        load_default_contract(session, settings.contract_path)
        seed_demo_users(session)
    if settings.warm_up_model:
        warm_up_in_background(settings)
    yield


app = FastAPI(title="VeriClaim intake API", version="0.2.0", lifespan=lifespan)
# Credentials are allowed so the workspace's session cookie is sent; the origins are an explicit list (never '*').
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["GET", "POST"],
                   allow_headers=["*"], allow_credentials=True, expose_headers=["Content-Disposition"])
app.include_router(auth_router)  # sign-in for the insurer workspace
app.include_router(admin_router)  # the admin workspace (specs/002-admin-workspace), staff only


class PolicyCheck(BaseModel):
    """Answer of GET /policies/{policy_id}: was the policy found, is it active on the accident date, is this kind
    of event covered, and the deductible.
    """
    found: bool
    policy_id: str
    active_on_incident_date: bool | None = None
    type_covered: bool | None = None
    coverage: list[str] = []
    deductible_eur: float | None = None
    effective_from: date | None = None
    effective_to: date | None = None


class AttachmentOut(BaseModel):
    """One file of a claim, as the API returns it: its path, type and quality."""
    path: str
    detected_type: str
    quality: str
    note: str | None


class ClaimOut(BaseModel):
    """A stored claim, as the API returns it: its id, the result of step 1, and its files."""
    claim_id: str
    status: str
    error_state: str | None
    validation_errors: list[dict[str, Any]]
    missing_documents: list[str]
    attachments: list[AttachmentOut]
    contact_email: str | None = None
    created_at: datetime


def _claim_out(session: Session, row: ClaimRow) -> ClaimOut:
    """Turn a row of the `claims` table into the API answer, adding the type and quality of each of its files.
    """
    files = {f.path: f for f in session.query(AttachmentFileRow).filter(AttachmentFileRow.path.in_(row.attachments))}
    return ClaimOut(
        claim_id=row.claim_id, status=row.status, error_state=row.error_state,
        validation_errors=row.validation_errors, missing_documents=list(row.missing_documents),
        attachments=[AttachmentOut(path=p, detected_type=files[p].detected_type, quality=files[p].quality,
                                   note=files[p].quality_note) for p in row.attachments if p in files],
        contact_email=row.contact_email, created_at=row.created_at,
    )


class AgentRunOut(BaseModel):
    """One run of a step 2 agent on a claim: ok or error, which model, how many records."""
    agent: str
    status: str
    model: str | None
    evidence_count: int
    errors: list[str]
    seconds: float | None = None
    ran_at: datetime


class EvidencesOut(BaseModel):
    """The evidence records of a claim (contracts/evidence-store.schema.json) and the agent runs behind them."""
    claim_id: str
    evidences: list[Evidence]
    runs: list[AgentRunOut]


async def _read_upload(upload: UploadFile) -> bytes:
    """Read an uploaded file into memory. Refuses it with error 413 if it is bigger than the size limit."""
    limit = get_settings().max_file_bytes
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"{upload.filename} is larger than {limit // (1024 * 1024)} MB")
    return data


@app.get("/health")
def health(session: SessionDep) -> dict[str, str]:
    """Tell if the server is up and Postgres answers."""
    session.execute(text("select 1"))
    return {"status": "ok"}


@app.get("/policies/{policy_id}", response_model=PolicyCheck)
def check_policy(
    policy_id: str,
    session: SessionDep,
    incident_date: date | None = None,
    incident_type: IncidentType | None = None,
) -> PolicyCheck:
    """Used by the first screen of the portal (Policy and accident): find the policy and tell if it is active on
    the accident date, if this kind of event is covered, and the deductible. Saves nothing.
    """
    policy = load_policies(session).get(policy_id.strip())
    if policy is None:
        return PolicyCheck(found=False, policy_id=policy_id)
    active = None if incident_date is None else policy.effective_from <= incident_date <= policy.effective_to
    covered = None
    if incident_type is not None:
        guarantee = COVERAGE_FOR_TYPE[incident_type]
        covered = guarantee is not None and guarantee in policy.coverage
    return PolicyCheck(found=True, policy_id=policy.policy_id, active_on_incident_date=active, type_covered=covered,
                       coverage=policy.coverage, deductible_eur=policy.deductible_eur,
                       effective_from=policy.effective_from, effective_to=policy.effective_to)


@app.post("/files/check", response_model=FileCheck)
async def check_one_file(file: Annotated[UploadFile, File()],
                         slot: Annotated[str | None, Form()] = None) -> FileCheck:
    """Used by the portal each time a file is added: check it right away (type, quality, what the photo shows for
    its slot, the kind and total of a document) so the customer can fix a problem before sending. Saves nothing.
    The image models run in a worker thread, so other requests are not held up.
    """
    if slot is not None and slot not in UPLOAD_SLOTS:
        raise HTTPException(status_code=422, detail="unknown slot")
    data = await _read_upload(file)
    return await run_in_threadpool(check_file, file.filename or "file", data, slot)


EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
PHONE = re.compile(r"^\+?[0-9 ().-]{6,20}$")
UPLOAD_SLOTS = ("damage_closeup", "whole_car", "number_plate", "repair_estimate", "constat", "garage_invoice",
                "voice_statement")


def _contact(email: str, phone: str | None) -> tuple[str, str | None]:
    """The contact details, cleaned; 422 when the email (required) or the phone (optional) is not valid."""
    email = email.strip()
    if len(email) > 254 or not EMAIL.match(email):
        raise HTTPException(status_code=422, detail="enter a valid email address")
    phone = (phone or "").strip() or None
    if phone and not PHONE.match(phone):
        raise HTTPException(status_code=422, detail="enter a valid phone number, or leave it empty")
    return email, phone


async def _save_upload(folder_claim: str, slot: str, upload: UploadFile) -> tuple[str, FileCheck, bytes]:
    """Save one upload under its slot name (damage_closeup.jpg ...) and check it. Returns (path, check, bytes)."""
    settings = get_settings()
    content = await _read_upload(upload)
    suffix = PurePosixPath(upload.filename or "").suffix.lower()[:8]
    name = f"{slot}{suffix}"
    folder = settings.uploads_dir / folder_claim
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(content)
    return f"data/uploads/{folder_claim}/{name}", await run_in_threadpool(check_file, name, content), content


@app.post("/claims", response_model=ClaimOut, status_code=201)
async def send_claim(
    session: SessionDep,
    background: BackgroundTasks,
    policy_id: Annotated[str, Form()],
    incident_date: Annotated[str, Form()],
    incident_type: Annotated[str, Form()],
    description: Annotated[str, Form()],
    contact_email: Annotated[str, Form()],
    contact_phone: Annotated[str | None, Form()] = None,
    locale: Annotated[str, Form()] = "en",
    incident_location: Annotated[str | None, Form()] = None,
    estimated_amount_eur: Annotated[str | None, Form()] = None,
    damage_closeup: Annotated[UploadFile | None, File()] = None,
    whole_car: Annotated[UploadFile | None, File()] = None,
    number_plate: Annotated[UploadFile | None, File()] = None,
    repair_estimate: Annotated[UploadFile | None, File()] = None,
    constat: Annotated[UploadFile | None, File()] = None,
    garage_invoice: Annotated[UploadFile | None, File()] = None,
    voice_statement: Annotated[UploadFile | None, File()] = None,
) -> ClaimOut:
    """Used by the 'Send my claim' button: save the files in data/uploads/<claim_id>/, run step 1 on the claim,
    store it in Postgres, and return the result. A claim with errors is stored too, for a person to review.
    After the answer is sent, the image agent and the document model read its files and the claim is decided
    (see GET /claims/{id}/documents and GET /admin/claims/{id}/decision).
    """
    settings = get_settings()
    email, phone = _contact(contact_email, contact_phone)
    # Each file is saved under its slot name, so the path says what it is (damage_closeup.jpg ...).
    claim_id = f"CLM-WEB-{uuid.uuid4().hex[:8].upper()}"
    uploads = {"damage_closeup": damage_closeup, "whole_car": whole_car, "number_plate": number_plate,
               "repair_estimate": repair_estimate, "constat": constat, "garage_invoice": garage_invoice,
               "voice_statement": voice_statement}

    # Save each file on disk and check it.
    files: dict[str, tuple[FileCheck, bytes]] = {}
    for slot, upload in uploads.items():
        if upload is None or not upload.filename:
            continue
        path, check, content = await _save_upload(claim_id, slot, upload)
        files[path] = (check, content)

    # The amount comes as text from the form: "1850,50" -> 1850.5.
    amount: Any = estimated_amount_eur
    try:
        amount = float(estimated_amount_eur.replace(",", ".")) if estimated_amount_eur else None
    except ValueError:
        pass  # left as text: the schema check names the field
    # Build the claim in the claims.json shape, run step 1, and store it.
    raw = {
        "claim_id": claim_id,
        "policy_id": policy_id.strip(),
        "incident": {"date": incident_date, "type": incident_type, "description": description,
                     "location": incident_location or None},
        "estimated_amount_eur": amount,
        "attachments": list(files),
        "reported_by": "policyholder",
    }
    result = validate_claim(raw, load_policies(session), {p: f[0] for p, f in files.items()},
                            settings.effective_today())
    row = save_claim(session, claim_id, raw, result, files)
    row.contact_email, row.contact_phone = email, phone
    email_id = queue_confirmation(session, claim_id, email, "fr" if locale == "fr" else "en")
    session.commit()
    background.add_task(deliver, email_id)  # the confirmation email, after the answer is sent
    if settings.extract_on_submit or settings.analyse_on_submit:
        background.add_task(run_after_submit, claim_id)  # agents, then the decision, after the answer is sent
    return _claim_out(session, row)


# --------------------------------------------------------------------------- tracking (customer)


class TrackRequest(BaseModel):
    reference: str
    email: str


class TrackFile(BaseModel):
    slot: str | None
    name: str
    readable: bool
    note: str | None


class TrackOut(BaseModel):
    """What the customer sees of their claim: where it is, its files, and what is missing. Never the fraud score."""

    claim_id: str
    created_at: datetime
    stage: str  # received | checking | advisor | decided
    outcome: str | None  # covered | not_covered, once decided
    amount_eur: float | None  # what will be paid, once decided and covered
    files: list[TrackFile]
    missing_documents: list[str]


def _own_claim(session: Session, reference: str, email: str) -> ClaimRow:
    """The claim, when the reference and the email match; the same 404 for a wrong reference or a wrong email, so
    neither can be guessed one at a time.
    """
    row = session.get(ClaimRow, reference.strip().upper())
    stored = (row.contact_email or "").strip().lower() if row else ""
    if row is None or not stored or not hmac.compare_digest(stored, email.strip().lower()):
        raise HTTPException(status_code=404, detail="no claim with this reference and email")
    return row


def _stage(session: Session, row: ClaimRow) -> tuple[str, str | None, float | None]:
    """Where the claim is, for the customer. On the latest decision, a claims handler's confirm or override settles
    it; an automatic decision is settled at once; anything else is with an advisor. A suspicion (cleared or
    confirmed) is never shown to the customer.
    """
    decision = session.scalars(select(DecisionRow).where(DecisionRow.claim_id == row.claim_id)
                               .order_by(DecisionRow.decision_id.desc())).first()
    if decision is None:
        return ("advisor" if row.status == "human_review" else "checking"), None, None
    settled = [r for r in reviews_of(session, decision.decision_id) if r.action in ("confirm", "override")]
    if settled:
        return "decided", settled[-1].decision, settled[-1].eligible_amount_eur
    if decision.route != "automatic":
        return "advisor", None, None
    return "decided", decision.decision, decision.record.get("eligible_amount_eur")


def _track_out(session: Session, row: ClaimRow) -> TrackOut:
    files = {f.path: f for f in session.scalars(select(AttachmentFileRow).where(
        AttachmentFileRow.path.in_(row.attachments)))}
    stage, outcome, amount = _stage(session, row)
    return TrackOut(
        claim_id=row.claim_id, created_at=row.created_at, stage=stage, outcome=outcome, amount_eur=amount,
        files=[TrackFile(slot=next((s for s in UPLOAD_SLOTS if PurePosixPath(p).stem == s), None),
                         name=PurePosixPath(p).name, readable=files[p].quality == "ok", note=files[p].quality_note)
               for p in row.attachments if p in files],
        missing_documents=list(row.missing_documents))


@app.post("/claims/track", response_model=TrackOut)
def track_claim(body: TrackRequest, session: SessionDep) -> TrackOut:
    """The 'Track my claim' page: the claim's progress, for the reference and the email given when it was sent."""
    return _track_out(session, _own_claim(session, body.reference, body.email))


@app.post("/claims/track/files", response_model=TrackOut)
async def replace_claim_file(
    session: SessionDep,
    background: BackgroundTasks,
    reference: Annotated[str, Form()],
    email: Annotated[str, Form()],
    slot: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
) -> TrackOut:
    """Add a file to a sent claim, or replace the one in the same slot (a photo that could not be read...). The
    claim is read and decided again, and the change is kept in its history.
    """
    row = _own_claim(session, reference, email)
    if slot not in UPLOAD_SLOTS:
        raise HTTPException(status_code=422, detail="unknown slot")
    path, check, content = await _save_upload(row.claim_id, slot, file)
    old = [p for p in row.attachments if PurePosixPath(p).stem == slot]
    save_claim_file(session, path, check, content)
    row.attachments = [p for p in row.attachments if p not in old] + [path]
    if slot == "repair_estimate" and "repair_estimate" in row.missing_documents:
        row.missing_documents = [m for m in row.missing_documents if m != "repair_estimate"]
    if slot in ("damage_closeup", "whole_car") and "damage_photo" in row.missing_documents:
        row.missing_documents = [m for m in row.missing_documents if m != "damage_photo"]
    session.add(ClaimEventRow(claim_id=row.claim_id, kind="file_replaced" if old else "file_added", actor="customer",
                              detail={"slot": slot, "path": path, "replaced": old}))
    session.commit()
    settings = get_settings()
    if settings.extract_on_submit or settings.analyse_on_submit:
        background.add_task(run_after_submit, row.claim_id)
    return _track_out(session, row)


@app.get("/claims/{claim_id}", response_model=ClaimOut)
def get_claim(claim_id: str, session: SessionDep, _: StaffDep) -> ClaimOut:
    """Return a stored claim with its step 1 result (staff only). Error 404 if the claim does not exist."""
    row = session.get(ClaimRow, claim_id)
    if row is None:
        raise HTTPException(status_code=404, detail="claim not found")
    return _claim_out(session, row)


@app.get("/claims/{claim_id}/evidences", response_model=EvidencesOut)
def get_evidences(claim_id: str, session: SessionDep, _: StaffDep) -> EvidencesOut:
    """Return the evidence records the step 2 agents wrote for a claim (staff only). 404 if no such claim."""
    if session.get(ClaimRow, claim_id) is None:
        raise HTTPException(status_code=404, detail="claim not found")
    runs = [AgentRunOut(agent=r.agent, status=r.status, model=r.model, evidence_count=r.evidence_count,
                        errors=list(r.errors), seconds=r.seconds, ran_at=r.ran_at)
            for r in load_runs(session, claim_id)]
    return EvidencesOut(claim_id=claim_id, evidences=load_evidences(session, claim_id), runs=runs)


class DocumentOut(BaseModel):
    """What the document model read in one document of a claim (a row of document_extractions)."""

    path: str
    status: str
    error: str | None
    declared_type: str | None
    document_type: str | None
    document_date: date | None
    incident_date: date | None
    reference: str | None
    issuer: str | None
    vehicle_plate: str | None
    damage_zone: str | None
    damaged_parts: list[str]
    total_excl_tax: float | None
    vat: float | None
    total_incl_tax: float | None
    currency: str | None
    rules_agree: bool | None
    confidence: float
    failed_checks: list[str]
    seconds: float
    model: str


@app.get("/claims/{claim_id}/documents", response_model=list[DocumentOut])
def get_claim_documents(claim_id: str, session: SessionDep, _: StaffDep) -> list[DocumentOut]:
    """What was read in each document of a claim. An empty list means the documents are not read yet (reading
    starts right after the claim is sent and takes a few seconds per document). Error 404 if no such claim.
    """
    if session.get(ClaimRow, claim_id) is None:
        raise HTTPException(status_code=404, detail="claim not found")
    rows = session.scalars(select(DocumentExtractionRow).where(DocumentExtractionRow.claim_id == claim_id)
                           .order_by(DocumentExtractionRow.path))
    return [
        DocumentOut(
            path=r.path, status=r.status, error=r.error, declared_type=r.declared_type,
            document_type=r.document_type,
            document_date=r.document_date, incident_date=r.incident_date, reference=r.reference, issuer=r.issuer,
            vehicle_plate=r.vehicle_plate, damage_zone=r.damage_zone, damaged_parts=list(r.damaged_parts),
            total_excl_tax=r.total_excl_tax, vat=r.vat, total_incl_tax=r.total_incl_tax, currency=r.currency,
            rules_agree=r.rules_agree, confidence=float(r.confidence),
            failed_checks=[c["name"] for c in r.checks if c.get("ok") is False], seconds=float(r.seconds),
            model=r.model,
        )
        for r in rows
    ]
