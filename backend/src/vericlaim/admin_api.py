"""The admin workspace API (/admin), used by the insurer side of the front end (specs/002-admin-workspace).

Every route needs a signed-in staff member (auth.py): 401 without a session. Reading is open to the three roles;
every action that changes data checks on the server that the session's role is admin (403 otherwise), except the
review of a decision, which a claims handler (or the admin) makes. The role comes from the database, never from the
browser.

The workspace reads and records. The system's decision is never changed: a handler who confirms or overrides it
adds a line, with their reason, to the claim's history, and that line is what the customer is told. Re-running an
agent and resetting the demo run the same code as the command-line tools, in the background, one run at a time.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from functools import partial
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import vericlaim.documents as documents
import vericlaim.letter as letter
from vericlaim.agents.audio_agent import AUDIO_AGENT, run_audio_agent
from vericlaim.agents.image_agent import AgentConfig
from vericlaim.agents.side_reader import SIDE_AGENT, OllamaSideModel, run_side_reader
from vericlaim.analyse import IMAGE_AGENT, run_image_agent
from vericlaim.auth import HandlerDep, Staff, current_staff, log_event, require_role
from vericlaim.clauses import store_contract, version_with_bytes
from vericlaim.config import get_settings
from vericlaim.db import (
    AgentRunRow,
    AttachmentFileRow,
    ClaimDeletionRow,
    ClaimEventRow,
    ClaimRow,
    ClauseRow,
    ContractVersionRow,
    DecisionRow,
    DocumentExtractionRow,
    EmailRow,
    EvidenceRow,
    LetterRow,
    PolicyRow,
    ReviewRow,
    get_session,
    init_db,
    new_session,
)
from vericlaim.models import DecisionRecord, EvidenceStore
from vericlaim.notify import deliver
from vericlaim.orchestrator import (
    decide_claim,
    default_models,
    guarded,
    image_models,
    latest_decision,
    one_run_at_a_time,
    run_claim,
    safely,
    speech_model,
    statement_reader,
)
from vericlaim.reviews import (
    SETTLING_ACTIONS,
    Reviewer,
    ReviewIn,
    ReviewOut,
    add_review,
    review_out,
    reviews_of,
    waiting_for,
)
from vericlaim.stages import STAGE_CHANGED, SetStage, Stage, customer_stage
from vericlaim.store import load_dataset
from vericlaim.triage import DocumentFacts, FileFacts, Flag, group_of, slot_of, triage
from vericlaim.worklist import (
    Alert,
    Assignee,
    Tag,
    alerts_of,
    assignee,
    other_driver_claims,
    staff_names,
    tags_of,
)

SessionDep = Annotated[Session, Depends(get_session)]

Guarantee = Literal["collision_damage", "theft", "glass", "third_party_liability"]
# always listed on the operations page, even before their first run
AGENTS = ("form_agent", "image_agent", "document_agent", "audio_agent", "side_reader")


router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(current_staff)])
AdminOnly = [Depends(require_role("admin"))]


# --------------------------------------------------------------------------- answers


class LastRun(BaseModel):
    """The last run of one agent on one claim."""

    status: str
    evidence_count: int
    ran_at: datetime


class DecisionSummary(BaseModel):
    """The latest decision of a claim, for the claims list (and its queues): who has to act on it next, and the
    last review it got.
    """

    decision: str
    route: str
    fraud_risk: str
    rule: int
    decided_at: datetime
    waiting_for: Reviewer | None = None
    review: ReviewOut | None = None


class DecisionOut(BaseModel):
    """The latest decision of a claim, the EvidenceStore the arbiter read to make it, and what people did with it."""

    decision_id: int  # sent back with a review
    record: DecisionRecord
    store: EvidenceStore
    decided_at: datetime
    times_decided: int
    waiting_for: Reviewer | None
    reviews: list[ReviewOut]  # oldest first


class AdminClaimRow(BaseModel):
    """One line of the claims list."""

    claim_id: str
    policy_id: str | None
    incident_date: date | None
    incident_type: str | None
    estimated_amount_eur: float | None
    status: str
    error_state: str | None
    missing_documents: list[str]
    file_count: int
    evidence_count: int
    last_runs: dict[str, LastRun]  # agent -> its last run
    decision: DecisionSummary | None = None
    attention: list[Flag] = []  # what a person should look at (triage.py); empty for a clean claim
    assigned: Assignee | None = None  # who has the claim (worklist.py)
    tags: list[Tag] = []
    alerts: list[Alert] = []  # the tasks that wait on it, with how long
    created_at: datetime


class AdminFile(BaseModel):
    """One file listed by a claim. `stored` is false when the claim lists a file that was never received."""

    path: str
    stored: bool
    detected_type: str | None = None
    content_type: str | None = None
    quality: str | None = None
    note: str | None = None
    size_bytes: int | None = None
    slot: str | None = None  # the portal slot it was sent in (damage_closeup, repair_estimate...)
    group: str = "other"  # photo | document | voice | other: where the claim page shows it


class AdminPolicy(BaseModel):
    """A policy, with the version of the general conditions it was signed under and how many claims use it."""

    policy_id: str
    product: str | None
    effective_from: date
    effective_to: date
    coverage: list[str]
    deductible_eur: float
    contract_version: int
    claim_count: int = 0


class AdminClaim(BaseModel):
    """What the claim page needs besides the existing evidence and document routes: the form, the step 1 result,
    the files and the policy.
    """

    claim_id: str
    policy_id: str | None
    incident_date: date | None
    incident_type: str | None
    incident_location: str | None
    description: str | None
    estimated_amount_eur: float | None
    reported_by: str | None
    status: str
    error_state: str | None
    validation_errors: list[dict[str, Any]]
    missing_documents: list[str]
    files: list[AdminFile]
    policy: AdminPolicy | None
    attention: list[Flag] = []
    contact_email: str | None = None
    contact_phone: str | None = None
    assigned: Assignee | None = None
    tags: list[Tag] = []
    alerts: list[Alert] = []
    vehicle_model: str | None = None  # read from a document (the repair estimate), not from the policy
    created_at: datetime


class NewPolicy(BaseModel):
    """The add-policy form. `contract_version` defaults to the latest version of the general conditions."""

    policy_id: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9-]+$")
    product: str | None = Field(default=None, max_length=40)
    effective_from: date
    effective_to: date
    coverage: list[Guarantee] = Field(min_length=1)
    deductible_eur: float = Field(ge=0, le=100_000)
    contract_version: int | None = None

    @model_validator(mode="after")
    def _dates_in_order(self) -> NewPolicy:
        """The policy must end after it starts."""
        if self.effective_to < self.effective_from:
            raise ValueError("the end date is before the start date")
        return self


class ContractVersionOut(BaseModel):
    """One version of the general conditions."""

    version: int
    title: str
    source_name: str
    clause_count: int
    policy_count: int
    created_at: datetime


class ClauseOut(BaseModel):
    """One clause, quoted word for word."""

    clause_id: str
    title: str
    text: str
    position: int


class AgentFigures(BaseModel):
    """How one agent is running: runs, failures, mean time, and the last errors (newest first)."""

    agent: str
    runs: int
    ok: int
    error: int
    mean_seconds: float | None
    last_run: datetime | None
    last_errors: list[str]


class Operations(BaseModel):
    """The operations page: the agents, and the claims per status."""

    agents: list[AgentFigures]
    claims_by_status: dict[str, int]


# --------------------------------------------------------------------------- claims


def _claim_or_404(session: Session, claim_id: str) -> ClaimRow:
    """The claim, or error 404."""
    claim = session.get(ClaimRow, claim_id)
    if claim is None:
        raise HTTPException(status_code=404, detail="claim not found")
    return claim


_READ_NOTE = re.compile(r"^Read: ([\d,]+(?:\.\d+)?) ")
_AGENT_NAMES = {"image_agent": "Photo reading", "document_agent": "Document reading", "policy_rag": "Contract search"}


def _attention(session: Session, claims: list[ClaimRow], last: dict[str, dict[str, LastRun]]) -> dict[str, list[Flag]]:
    """The triage flags of each claim, with the files and document readings loaded in two queries."""
    paths = [p for c in claims for p in c.attachments]
    files = {f.path: f for f in session.scalars(select(AttachmentFileRow).where(AttachmentFileRow.path.in_(paths)))}
    docs: dict[str, list[DocumentFacts]] = {}
    ids = [c.claim_id for c in claims]
    for d in session.scalars(select(DocumentExtractionRow).where(DocumentExtractionRow.claim_id.in_(ids))):
        docs.setdefault(d.claim_id, []).append(DocumentFacts(
            path=d.path, status=d.status, total=float(d.total_incl_tax) if d.total_incl_tax is not None else None,
            date_found=d.document_date is not None, issuer=d.issuer))
    out: dict[str, list[Flag]] = {}
    for c in claims:
        facts = [FileFacts(path=p, detected_type=files[p].detected_type, quality=files[p].quality,
                           note=files[p].quality_note) for p in c.attachments if p in files]
        totals = [float(m.group(1).replace(",", "")) for f in facts if f.note and (m := _READ_NOTE.match(f.note))]
        failed = [_AGENT_NAMES.get(a, a) for a, r in last.get(c.claim_id, {}).items() if r.status == "error"]
        out[c.claim_id] = triage(
            description=c.incident_description, location=c.incident_location,
            claimed=float(c.estimated_amount_eur) if c.estimated_amount_eur is not None else None,
            missing_documents=list(c.missing_documents), validation_errors=c.validation_errors,
            error_state=c.error_state, files=facts, documents=docs.get(c.claim_id, []), checked_totals=totals,
            failed_agents=failed)
    return out


def _last_runs(session: Session, claim_ids: list[str] | None = None) -> dict[str, dict[str, LastRun]]:
    """The last run of each agent on each claim."""
    stmt = select(AgentRunRow).order_by(AgentRunRow.run_id)
    if claim_ids is not None:
        stmt = stmt.where(AgentRunRow.claim_id.in_(claim_ids))
    last: dict[str, dict[str, LastRun]] = {}
    for run in session.scalars(stmt):
        last.setdefault(run.claim_id, {})[run.agent] = LastRun(status=run.status, evidence_count=run.evidence_count,
                                                               ran_at=run.ran_at)
    return last


@router.get("/claims", response_model=list[AdminClaimRow])
def list_claims(session: SessionDep, status: str | None = None) -> list[AdminClaimRow]:
    """Every claim, newest first, with its step 1 result, its number of records, the last run of each agent and its
    latest decision.
    """
    stmt = select(ClaimRow).order_by(ClaimRow.created_at.desc(), ClaimRow.claim_id.desc())
    if status:
        stmt = stmt.where(ClaimRow.status == status)
    claims = list(session.scalars(stmt))
    counts = dict(session.execute(select(EvidenceRow.claim_id, func.count()).group_by(EvidenceRow.claim_id)).all())
    last = _last_runs(session)
    attention = _attention(session, claims, last)
    latest = {d.claim_id: d for d in session.scalars(select(DecisionRow).order_by(DecisionRow.decision_id))}
    reviews: dict[int, list[ReviewRow]] = {}
    for review in session.scalars(select(ReviewRow).order_by(ReviewRow.review_id)):
        reviews.setdefault(review.decision_id, []).append(review)
    decided: dict[str, DecisionSummary] = {}
    settled: set[str] = set()
    for claim_id, d in latest.items():
        done = reviews.get(d.decision_id, [])
        decided[claim_id] = DecisionSummary(decision=d.decision, route=d.route, fraud_risk=d.fraud_risk, rule=d.rule,
                                            decided_at=d.decided_at,
                                            waiting_for=waiting_for(d.route, [r.action for r in done]),
                                            review=review_out(done[-1]) if done else None)
        if any(r.action in SETTLING_ACTIONS for r in done):
            settled.add(claim_id)
    work = _worklist(session, claims, decided, settled)
    return [
        AdminClaimRow(claim_id=c.claim_id, policy_id=c.policy_id, incident_date=c.incident_date,
                      incident_type=c.incident_type, estimated_amount_eur=c.estimated_amount_eur, status=c.status,
                      error_state=c.error_state, missing_documents=list(c.missing_documents),
                      file_count=len(c.attachments), evidence_count=counts.get(c.claim_id, 0),
                      last_runs=last.get(c.claim_id, {}), decision=decided.get(c.claim_id),
                      attention=attention[c.claim_id], created_at=c.created_at, **work[c.claim_id])
        for c in claims
    ]


def _worklist(session: Session, claims: list[ClaimRow], decided: dict[str, DecisionSummary],
              settled: set[str]) -> dict[str, dict[str, Any]]:
    """The assignee, tags and alerts of each claim (worklist.py), with the files and staff loaded once."""
    staff = staff_names(session)
    paths = [p for c in claims for p in c.attachments]
    files = {f.path: f for f in session.scalars(select(AttachmentFileRow).where(AttachmentFileRow.path.in_(paths)))}
    others = other_driver_claims(session, claims)
    out = {}
    for c in claims:
        d = decided.get(c.claim_id)
        reviewed = d is not None and d.review is not None
        out[c.claim_id] = {
            "assigned": assignee(staff, c.assigned_to),
            "tags": tags_of(c, reviewed, c.claim_id in others),
            "alerts": alerts_of(c, files, d.waiting_for if d else None, d.decided_at if d else None,
                                c.claim_id in settled),
        }
    return out


def _policy_out(row: PolicyRow, claim_count: int = 0) -> AdminPolicy:
    """A row of `policies` as the API returns it."""
    return AdminPolicy(policy_id=row.policy_id, product=row.product, effective_from=row.effective_from,
                       effective_to=row.effective_to, coverage=list(row.coverage),
                       deductible_eur=float(row.deductible_eur), contract_version=row.contract_version,
                       claim_count=claim_count)


@router.get("/claims/{claim_id}", response_model=AdminClaim)
def get_claim(claim_id: str, session: SessionDep) -> AdminClaim:
    """The form, the step 1 result, the files (in the claim's order) and the policy of one claim."""
    c = _claim_or_404(session, claim_id)
    stored = {f.path: f for f in session.scalars(select(AttachmentFileRow).where(
        AttachmentFileRow.path.in_(c.attachments)))}
    files = [AdminFile(path=p, stored=True, detected_type=stored[p].detected_type, content_type=stored[p].content_type,
                       quality=stored[p].quality, note=stored[p].quality_note, size_bytes=stored[p].size_bytes,
                       slot=slot_of(p), group=group_of(p, stored[p].detected_type))
             if p in stored else AdminFile(path=p, stored=False, slot=slot_of(p), group=group_of(p, None))
             for p in c.attachments]
    policy = session.get(PolicyRow, c.policy_id) if c.policy_id else None
    row = latest_decision(session, c.claim_id)
    summary, settled = {}, set()
    if row is not None:
        done = reviews_of(session, row.decision_id)
        summary[c.claim_id] = DecisionSummary(decision=row.decision, route=row.route, fraud_risk=row.fraud_risk,
                                              rule=row.rule, decided_at=row.decided_at,
                                              waiting_for=waiting_for(row.route, [r.action for r in done]),
                                              review=review_out(done[-1]) if done else None)
        if any(r.action in SETTLING_ACTIONS for r in done):
            settled.add(c.claim_id)
    vehicle = session.scalars(select(DocumentExtractionRow.vehicle_make_model).where(
        DocumentExtractionRow.claim_id == c.claim_id, DocumentExtractionRow.vehicle_make_model.is_not(None))).first()
    return AdminClaim(claim_id=c.claim_id, policy_id=c.policy_id, incident_date=c.incident_date,
                      incident_type=c.incident_type, incident_location=c.incident_location,
                      description=c.incident_description, estimated_amount_eur=c.estimated_amount_eur,
                      reported_by=c.reported_by, status=c.status, error_state=c.error_state,
                      validation_errors=c.validation_errors, missing_documents=list(c.missing_documents),
                      files=files, policy=_policy_out(policy) if policy else None,
                      attention=_attention(session, [c], _last_runs(session, [c.claim_id]))[c.claim_id],
                      contact_email=c.contact_email, contact_phone=c.contact_phone, created_at=c.created_at,
                      vehicle_model=vehicle, **_worklist(session, [c], summary, settled)[c.claim_id])


@router.get("/claims/{claim_id}/files")
def get_claim_file(claim_id: str, path: str, session: SessionDep) -> Response:
    """The bytes of one file of the claim, only if the claim lists it. Served sandboxed and with no type guessing,
    so an SVG or HTML file cannot run a script in the browser.
    """
    claim = _claim_or_404(session, claim_id)
    row = session.get(AttachmentFileRow, path) if path in claim.attachments else None
    if row is None:
        raise HTTPException(status_code=404, detail="this claim has no such file")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", PurePosixPath(path).name)
    return Response(row.content, media_type=row.content_type or "application/octet-stream", headers={
        "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
        "Content-Disposition": f'inline; filename="{name}"'})


# --------------------------------------------------------------------------- policies


@router.get("/policies", response_model=list[AdminPolicy])
def list_policies(session: SessionDep) -> list[AdminPolicy]:
    """Every policy, with its contract version and how many claims use it."""
    counts = dict(session.execute(select(ClaimRow.policy_id, func.count()).group_by(ClaimRow.policy_id)).all())
    return [_policy_out(p, counts.get(p.policy_id, 0))
            for p in session.scalars(select(PolicyRow).order_by(PolicyRow.policy_id))]


def _latest_version(session: Session) -> int | None:
    """The newest version of the general conditions, or None before any is loaded."""
    return session.scalar(select(func.max(ContractVersionRow.version)))


@router.post("/policies", response_model=AdminPolicy, status_code=201, dependencies=AdminOnly)
def add_policy(body: NewPolicy, session: SessionDep) -> AdminPolicy:
    """Add a policy. It is usable by the customer portal at once. A policy is never edited here."""
    if session.get(PolicyRow, body.policy_id) is not None:
        raise HTTPException(status_code=409, detail=f"policy {body.policy_id} already exists")
    version = body.contract_version or _latest_version(session)
    if version is None or session.get(ContractVersionRow, version) is None:
        raise HTTPException(status_code=422, detail=f"contract version {version} does not exist")
    row = PolicyRow(policy_id=body.policy_id, product=body.product, effective_from=body.effective_from,
                    effective_to=body.effective_to, coverage=list(dict.fromkeys(body.coverage)),
                    deductible_eur=body.deductible_eur, contract_version=version)
    session.add(row)
    session.commit()
    return _policy_out(row)


# --------------------------------------------------------------------------- general conditions


@router.get("/contracts", response_model=list[ContractVersionOut])
def list_contracts(session: SessionDep) -> list[ContractVersionOut]:
    """Every version of the general conditions, newest first, with its number of clauses and policies."""
    clauses = dict(session.execute(select(ClauseRow.version, func.count()).group_by(ClauseRow.version)).all())
    policies = dict(session.execute(select(PolicyRow.contract_version, func.count())
                                    .group_by(PolicyRow.contract_version)).all())
    return [ContractVersionOut(version=v.version, title=v.title, source_name=v.source_name,
                               clause_count=clauses.get(v.version, 0), policy_count=policies.get(v.version, 0),
                               created_at=v.created_at)
            for v in session.scalars(select(ContractVersionRow).order_by(ContractVersionRow.version.desc()))]


@router.get("/contracts/{version}", response_model=list[ClauseOut])
def get_contract(version: int, session: SessionDep) -> list[ClauseOut]:
    """The clauses of one version, in the order of the document."""
    if session.get(ContractVersionRow, version) is None:
        raise HTTPException(status_code=404, detail="contract version not found")
    rows = session.scalars(select(ClauseRow).where(ClauseRow.version == version).order_by(ClauseRow.position))
    return [ClauseOut(clause_id=r.clause_id, title=r.title, text=r.text, position=r.position) for r in rows]


@router.post("/contracts", response_model=ContractVersionOut, status_code=201, dependencies=AdminOnly)
async def upload_contract(file: Annotated[UploadFile, File()], session: SessionDep) -> ContractVersionOut:
    """Store a Markdown contract as the next version. Earlier versions do not change."""
    limit = get_settings().max_file_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"the contract is larger than {limit // (1024 * 1024)} MB")
    same = version_with_bytes(session, data)
    if same is not None:
        raise HTTPException(status_code=409, detail=f"this file is already version {same.version}")
    try:
        row = store_contract(session, PurePosixPath(file.filename or "contract.md").name, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    clause_count = session.scalar(select(func.count()).where(ClauseRow.version == row.version)) or 0
    return ContractVersionOut(version=row.version, title=row.title, source_name=row.source_name,
                              clause_count=clause_count, policy_count=0, created_at=row.created_at)


# --------------------------------------------------------------------------- agents


def rerun_and_decide(claim_id: str, agent: str) -> None:
    """Run one agent on one claim again (the document agent reads the documents again, even known ones; the side
    reader reads the description again), then decide the claim again from its new records. "decision" only decides
    again.
    """
    settings = get_settings()
    with one_run_at_a_time, new_session() as session:
        if session.get(ClaimRow, claim_id) is None:
            return
        if agent == "image":
            detector, locator = image_models()
            guarded(session, claim_id, IMAGE_AGENT, "image", lambda: run_image_agent(
                session, session.get(ClaimRow, claim_id), detector, AgentConfig.from_settings(settings), locator))
        elif agent == "document":
            client = documents.OllamaClient(settings)
            guarded(session, claim_id, documents.DOCUMENT_AGENT, "pdf",
                    lambda: documents.extract_claim(session, claim_id, client, settings, force=True))
        elif agent == "audio":
            transcriber, reader = speech_model(), statement_reader(settings)
            try:
                guarded(session, claim_id, AUDIO_AGENT, "audio",
                        lambda: run_audio_agent(session, claim_id, transcriber, settings, reader))
            finally:
                transcriber.unload()
        elif agent == "side" and settings.side_model:
            reader = OllamaSideModel(settings)
            guarded(session, claim_id, SIDE_AGENT, "form", lambda: run_side_reader(session, claim_id, reader))
        safely(session, claim_id, partial(decide_claim, session, claim_id))


@router.post("/claims/{claim_id}/rerun", status_code=202, dependencies=AdminOnly)
def rerun_agent(claim_id: str, agent: Literal["image", "document", "audio", "side", "decision"], session: SessionDep,
                background: BackgroundTasks) -> dict[str, str]:
    """Start one agent on one claim, then the decision. The answer comes at once; the run and the new decision then
    appear on the claim page.
    """
    _claim_or_404(session, claim_id)
    background.add_task(rerun_and_decide, claim_id, agent)
    return {"claim_id": claim_id, "agent": agent, "status": "started"}


@router.get("/claims/{claim_id}/decision", response_model=DecisionOut)
def get_decision(claim_id: str, session: SessionDep) -> DecisionOut:
    """The latest decision of the claim, the EvidenceStore it was made from, and how many times it was decided."""
    _claim_or_404(session, claim_id)
    row = latest_decision(session, claim_id)
    if row is None:
        raise HTTPException(status_code=404, detail="no decision yet")
    count = session.scalar(select(func.count()).where(DecisionRow.claim_id == claim_id)) or 0
    done = reviews_of(session, row.decision_id)
    return DecisionOut(decision_id=row.decision_id, record=DecisionRecord.model_validate(row.record),
                       store=EvidenceStore.model_validate(row.store), decided_at=row.decided_at, times_decided=count,
                       waiting_for=waiting_for(row.route, [r.action for r in done]),
                       reviews=[review_out(r) for r in done])


@router.post("/claims/{claim_id}/reviews", response_model=ReviewOut, status_code=201)
def review_decision(claim_id: str, review: ReviewIn, session: SessionDep,
                    staff: Annotated[Staff, Depends(current_staff)]) -> ReviewOut:
    """A person acts on the latest decision: a claims handler confirms or overrides it, a fraud analyst clears or
    confirms a suspicion (the rules are in reviews.py). The role and the signature (the person's name) come from
    the signed-in session, never from a header the browser chose.
    """
    _claim_or_404(session, claim_id)
    row = latest_decision(session, claim_id)
    if row is None:
        raise HTTPException(status_code=409, detail="the claim has no decision yet")
    added = add_review(session, row, staff.role, staff.name, review)
    if letter.after_review(session, added) is not None:  # the letter for the handler's decision, as a draft
        session.commit()
    return review_out(added)


class LetterOut(BaseModel):
    """A letter to the customer (letter.py): a draft a claims handler reads and signs, or the letter as sent."""

    letter_id: int
    decision_id: int
    review_id: int | None
    outcome: str
    amount_eur: float | None
    locale: str
    subject: str
    body: str
    citations: list[str]  # the records and clauses it is built on
    contract_version: int | None
    status: str  # draft | signed
    signed_by: str | None  # null on a signed letter: sent by the system (an automatic acceptance)
    signed_at: datetime | None
    to_address: str | None  # where it was emailed; null when the customer gave no address
    email_sent: bool | None  # null: not emailed; false: in the outbox (no mail server set up)
    current: bool  # it tells the claim's latest outcome (only a current draft can be signed)
    created_at: datetime


def _letter_out(session: Session, row: LetterRow) -> LetterOut:
    email = session.get(EmailRow, row.email_id) if row.email_id else None
    return LetterOut(letter_id=row.letter_id, decision_id=row.decision_id, review_id=row.review_id, outcome=row.outcome,
                     amount_eur=row.amount_eur, locale=row.locale, subject=row.subject, body=row.body,
                     citations=list(row.citations), contract_version=row.contract_version, status=row.status,
                     signed_by=row.signed_by, signed_at=row.signed_at,
                     to_address=email.to_address if email else None, email_sent=email.sent if email else None,
                     current=letter.is_current(session, row), created_at=row.created_at)


@router.get("/claims/{claim_id}/letters", response_model=list[LetterOut])
def claim_letters(claim_id: str, session: SessionDep) -> list[LetterOut]:
    """The claim's letters to the customer, newest first. A decision settled before letters existed gets its draft
    here; nothing is ever sent by reading.
    """
    _claim_or_404(session, claim_id)
    letter.ensure_draft(session, claim_id)
    session.commit()
    rows = session.scalars(select(LetterRow).where(LetterRow.claim_id == claim_id).order_by(LetterRow.letter_id.desc()))
    return [_letter_out(session, r) for r in rows]


@router.post("/claims/{claim_id}/letters/{letter_id}/sign", response_model=LetterOut)
def sign_letter(claim_id: str, letter_id: int, session: SessionDep, background: BackgroundTasks,
                staff: Annotated[Staff, Depends(require_role("claims_handler"))]) -> LetterOut:
    """A claims handler signs the draft with their name: it is sent to the customer (through the outbox) and shown
    on 'Track my claim'. A signed letter is never changed.
    """
    _claim_or_404(session, claim_id)
    row = session.get(LetterRow, letter_id)
    if row is None or row.claim_id != claim_id:
        raise HTTPException(status_code=404, detail="letter not found")
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="this letter is already signed")
    if not letter.is_current(session, row):
        raise HTTPException(status_code=409, detail="the claim was decided or reviewed again since: read the new "
                                                    "letter first")
    email_id = letter.sign(session, row, staff.name)
    log_event(session, claim_id, "letter_signed", staff, letter_id=row.letter_id, outcome=row.outcome,
              what="Letter signed and sent" if email_id else "Letter signed (no email address)")
    session.commit()
    if email_id is not None:
        background.add_task(deliver, email_id)  # after the answer, so a slow mail server never delays it
    return _letter_out(session, row)


MIN_REASON = 10  # characters: "ok" is not a reason


class EventOut(BaseModel):
    """One line of a claim's history: who did what, when."""

    kind: str
    actor: str
    role: str | None
    detail: dict[str, Any]
    at: datetime


REVIEW_KIND = {"confirm": "decision_confirmed", "override": "decision_overridden",
               "clear_suspicion": "suspicion_cleared", "confirm_suspicion": "suspicion_confirmed"}


def _history(session: Session, claim_id: str) -> list[EventOut]:
    """The claim's events and its reviews (every decision it had), newest first."""
    events = [EventOut(kind=r.kind, actor=r.actor, role=r.role, detail=r.detail or {}, at=r.at)
              for r in session.scalars(select(ClaimEventRow).where(ClaimEventRow.claim_id == claim_id))]
    reviews = [EventOut(kind=REVIEW_KIND.get(r.action, r.action), actor=r.reviewer, role=r.role, at=r.reviewed_at,
                        detail={"decision": r.decision, "amount_eur": r.eligible_amount_eur, "reason": r.reason,
                                "decision_id": r.decision_id})
               for r in session.scalars(select(ReviewRow).where(ReviewRow.claim_id == claim_id))]
    return sorted(events + reviews, key=lambda e: e.at, reverse=True)


@router.get("/claims/{claim_id}/history", response_model=list[EventOut])
def claim_history(claim_id: str, session: SessionDep) -> list[EventOut]:
    """Everything people did on the claim, newest first: reviews with their reasons, files the customer sent later,
    downloads.
    """
    _claim_or_404(session, claim_id)
    return _history(session, claim_id)


class AssignIn(BaseModel):
    """Who takes the claim: a username, or null to leave it unassigned."""

    username: str | None = None


@router.get("/staff", response_model=list[Assignee])
def list_staff(session: SessionDep) -> list[Assignee]:
    """The people a claim can be assigned to: claims handlers and fraud analysts (the admin does not review)."""
    return [Assignee(username=u.username, name=u.display_name, role=u.role)
            for u in staff_names(session).values() if u.role in ("claims_handler", "fraud_analyst")]


@router.post("/claims/{claim_id}/assign", response_model=Assignee | None)
def assign_claim(claim_id: str, body: AssignIn, session: SessionDep,
                 staff: Annotated[Staff, Depends(current_staff)]) -> Assignee | None:
    """Give the claim to someone. A handler or an analyst takes a claim, or lets go of their own; the admin gives any
    claim to any handler or analyst. Kept in the claim's history.
    """
    claim = _claim_or_404(session, claim_id)
    people = staff_names(session)
    target = body.username
    if target is not None and (target not in people or people[target].role not in ("claims_handler", "fraud_analyst")):
        raise HTTPException(status_code=422, detail="a claim is assigned to a claims handler or a fraud analyst")
    if staff.role != "admin":
        mine = target == staff.username or (target is None and claim.assigned_to == staff.username)
        if not mine:
            raise HTTPException(status_code=403, detail="you can take a claim or let go of your own; the admin "
                                                        "assigns claims to others")
    claim.assigned_to = target
    who = assignee(people, target)
    log_event(session, claim_id, "assigned", staff, assigned_to=target,
              what=f"Assigned to {who.name}" if who else "Unassigned")
    session.commit()
    return who


class MessageOut(BaseModel):
    """An email sent (or queued) to the customer about this claim."""

    to_address: str
    subject: str
    body: str
    sent: bool
    created_at: datetime


@router.get("/claims/{claim_id}/messages", response_model=list[MessageOut])
def claim_messages(claim_id: str, session: SessionDep) -> list[MessageOut]:
    """The emails to the customer about this claim, newest first."""
    _claim_or_404(session, claim_id)
    rows = session.scalars(select(EmailRow).where(EmailRow.claim_id == claim_id).order_by(EmailRow.email_id.desc()))
    return [MessageOut(to_address=r.to_address, subject=r.subject, body=r.body, sent=r.sent, created_at=r.created_at)
            for r in rows]


class StageOut(BaseModel):
    """What the customer sees on 'Track my claim', and whether a person can still change it."""

    stage: Stage
    by_person: bool
    expert: str | None
    can_change: bool  # False once the decision is settled by a review: change it with a review instead


class StageIn(BaseModel):
    """A claims handler moves the claim on the customer's timeline: being reviewed, or an expert assigned."""

    stage: SetStage
    expert: str | None = Field(default=None, max_length=120)  # the expert's name or firm, shown to the customer


def _stage_out(session: Session, claim: ClaimRow) -> StageOut:
    where = customer_stage(session, claim)
    settled = where.stage == "decided" and where.by_person
    return StageOut(stage=where.stage, by_person=where.by_person, expert=where.expert, can_change=not settled)


@router.get("/claims/{claim_id}/stage", response_model=StageOut)
def get_stage(claim_id: str, session: SessionDep) -> StageOut:
    """Where the claim is on the customer's timeline (Received, Being reviewed, Expert assigned, Decision)."""
    return _stage_out(session, _claim_or_404(session, claim_id))


@router.post("/claims/{claim_id}/stage", response_model=StageOut)
def set_stage(claim_id: str, body: StageIn, staff: HandlerDep, session: SessionDep) -> StageOut:
    """Move the claim on the customer's timeline (claims handler or admin). Kept in the claim's history; the
    customer sees it the next time they open 'Track my claim'. A settled decision is changed with a review.
    """
    claim = _claim_or_404(session, claim_id)
    if not _stage_out(session, claim).can_change:
        raise HTTPException(status_code=409, detail="the decision is settled: the customer already has it")
    expert = (body.expert or "").strip() or None
    if body.stage != "expert":
        expert = None
    log_event(session, claim_id, STAGE_CHANGED, staff, stage=body.stage, expert=expert,
              what="Expert assigned" + (f": {expert}" if expert else "") if body.stage == "expert"
              else "Being reviewed")
    session.commit()
    return _stage_out(session, claim)


@router.get("/operations", response_model=Operations)
def operations(session: SessionDep) -> Operations:
    """Runs, failures and mean time per agent (from agent_runs), and the number of claims per status."""
    runs = list(session.scalars(select(AgentRunRow).order_by(AgentRunRow.run_id.desc())))
    names = list(dict.fromkeys([*AGENTS, *sorted({r.agent for r in runs})]))
    agents = []
    for name in names:
        mine = [r for r in runs if r.agent == name]
        timed = [r.seconds for r in mine if r.seconds is not None]
        errors = [f"{r.claim_id}: {e}" for r in mine if r.status == "error" for e in r.errors]
        agents.append(AgentFigures(agent=name, runs=len(mine), ok=sum(r.status == "ok" for r in mine),
                                   error=sum(r.status == "error" for r in mine),
                                   mean_seconds=round(sum(timed) / len(timed), 2) if timed else None,
                                   last_run=mine[0].ran_at if mine else None, last_errors=errors[:5]))
    statuses = Counter(session.scalars(select(ClaimRow.status)))
    return Operations(agents=agents, claims_by_status=dict(statuses))


def run_agents_on_every_claim() -> None:
    """After a reset: every step on every claim, oldest first, as `python -m vericlaim run` does. A missing model only
    gives error records, and those claims go to a person; a claim that fails in another way is logged and the next
    one still runs.
    """
    settings = get_settings()
    with one_run_at_a_time, new_session() as session:
        models = default_models(settings)
        claim_ids = list(session.scalars(select(ClaimRow.claim_id).order_by(ClaimRow.created_at, ClaimRow.claim_id)))
        for claim_id in claim_ids:
            safely(session, claim_id, partial(run_claim, session, claim_id, models, settings))
        models.unload()


# --------------------------------------------------------------------------- deleting a claim


class DeleteIn(BaseModel):
    """The Admin types the claim's reference again (so the wrong claim is never deleted by a slip) and a reason."""
    confirm: str
    reason: str = Field(min_length=MIN_REASON, max_length=1000)

    @model_validator(mode="after")
    def _reason_has_words(self) -> DeleteIn:
        if len(self.reason.strip()) < MIN_REASON:
            raise ValueError(f"give a reason of at least {MIN_REASON} characters")
        return self


class DeletionOut(BaseModel):
    claim_id: str
    actor: str
    role: str | None
    reason: str
    detail: dict[str, Any]
    at: datetime


def _remove_upload(relative: str) -> bool:
    """Delete one uploaded file from disk. Only a file under the uploads folder is touched (never the dataset's
    own files), and its folder goes too once it is empty. Returns True when a file was deleted.
    """
    if not relative.startswith("data/uploads/"):
        return False
    root = get_settings().uploads_dir.resolve()
    target = (root / relative.removeprefix("data/uploads/")).resolve()
    if root not in target.parents or not target.is_file():
        return False
    target.unlink()
    folder = target.parent
    if folder != root and not any(folder.iterdir()):
        folder.rmdir()
    return True


@router.post("/claims/{claim_id}/delete", response_model=DeletionOut)
def delete_claim(claim_id: str, body: DeleteIn, session: SessionDep,
                 staff: Annotated[Staff, Depends(require_role("admin"))]) -> DeletionOut:
    """Delete a claim for good: the claim, its evidence, agent runs, decision, document readings, history, emails,
    and its files (rows and uploads on disk). A file another claim also lists is kept. One row in
    `claim_deletions` says who deleted it, when and why. Admin only; refused while an agent runs.
    """
    if body.confirm.strip() != claim_id:
        raise HTTPException(status_code=422, detail="type the claim's reference exactly to confirm")
    claim = _claim_or_404(session, claim_id)
    if not one_run_at_a_time.acquire(timeout=5):
        raise HTTPException(status_code=409, detail="an agent is still running: try again when it has finished")
    try:
        others = {p for paths in session.scalars(select(ClaimRow.attachments).where(ClaimRow.claim_id != claim_id))
                  for p in paths}
        own = [p for p in claim.attachments if p not in others]
        decision = session.scalars(select(DecisionRow).where(DecisionRow.claim_id == claim_id)
                                   .order_by(DecisionRow.decided_at.desc(), DecisionRow.decision_id.desc())).first()
        detail: dict[str, Any] = {
            "policy_id": claim.policy_id, "incident_type": claim.incident_type,
            "incident_date": str(claim.incident_date) if claim.incident_date else None,
            "status": claim.status, "files": len(claim.attachments),
            "decision": decision.decision if decision else None,
        }
        session.query(AttachmentFileRow).filter(AttachmentFileRow.path.in_(own)).delete(synchronize_session=False)
        session.query(EmailRow).filter(EmailRow.claim_id == claim_id).delete(synchronize_session=False)
        session.delete(claim)  # evidence, runs, decision, readings and history go with it (on delete cascade)
        deletion = ClaimDeletionRow(claim_id=claim_id, actor=staff.username, role=staff.role,
                                    reason=body.reason.strip(), detail=detail)
        session.add(deletion)
        session.commit()
        removed = sum(_remove_upload(p) for p in own)
        session.refresh(deletion)
    finally:
        one_run_at_a_time.release()
    return DeletionOut(claim_id=claim_id, actor=deletion.actor, role=deletion.role, reason=deletion.reason,
                       detail={**deletion.detail, "files_removed_from_disk": removed}, at=deletion.at)


@router.get("/deletions", response_model=list[DeletionOut], dependencies=AdminOnly)
def list_deletions(session: SessionDep) -> list[DeletionOut]:
    """The claims deleted by the Admin, newest first."""
    newest = (ClaimDeletionRow.at.desc(), ClaimDeletionRow.deletion_id.desc())
    rows = session.scalars(select(ClaimDeletionRow).order_by(*newest))
    return [DeletionOut(claim_id=r.claim_id, actor=r.actor, role=r.role, reason=r.reason, detail=r.detail, at=r.at)
            for r in rows]


@router.post("/reset-demo", status_code=202, dependencies=AdminOnly)
def reset_demo(background: BackgroundTasks) -> dict[str, Any]:
    """Delete every table and load the 4 synthetic claims, the 4 policies and contract version 1 again, then run
    the agents on them in the background. Claims sent from the portal are deleted too (their files stay on disk).
    Refused with 409 while an agent is running, so no run writes into tables that are being dropped.
    """
    if not one_run_at_a_time.acquire(timeout=5):
        raise HTTPException(status_code=409, detail="an agent is still running: try again when it has finished")
    try:
        init_db(reset=True)
        with new_session() as session:
            rows = load_dataset(session, get_settings())
    finally:
        one_run_at_a_time.release()
    background.add_task(run_agents_on_every_claim)
    return {"claims": [r.claim_id for r in rows], "agents": "started"}
