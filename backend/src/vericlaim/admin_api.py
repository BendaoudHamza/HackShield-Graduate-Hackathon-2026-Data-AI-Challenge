"""The admin workspace API (/admin), used by the insurer side of the front end (specs/002-admin-workspace).

There is no login. The front end sends the role chosen on /admin in the header `X-VeriClaim-Role`
(claims_handler, fraud_analyst or admin). Reading is open to the three roles; every action checks that the role
is admin. This is a role switch for a local demo, not security: anyone who can reach the API can send the header.

The workspace reads and records; it never decides. Re-running an agent and resetting the demo run the same code
as the command-line tools, in the background, one run at a time.
"""

from __future__ import annotations

import re
import threading
from collections import Counter
from datetime import date, datetime
from functools import lru_cache
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vericlaim.agents.detector import YoloDamageDetector
from vericlaim.agents.image_agent import AgentConfig
from vericlaim.agents.panels import YoloPanelLocator
from vericlaim.analyse import run_image_agent
from vericlaim.clauses import store_contract, version_with_bytes
from vericlaim.config import get_settings
from vericlaim.db import (
    AgentRunRow,
    AttachmentFileRow,
    ClaimRow,
    ClauseRow,
    ContractVersionRow,
    EvidenceRow,
    PolicyRow,
    get_session,
    init_db,
    new_session,
)
from vericlaim.documents import OllamaClient, extract_claim
from vericlaim.evidence_store import claims_to_analyse
from vericlaim.store import load_dataset

SessionDep = Annotated[Session, Depends(get_session)]

Guarantee = Literal["collision_damage", "theft", "glass", "third_party_liability"]
# always listed on the operations page, even before their first run
AGENTS = ("form_agent", "image_agent", "document_agent")


def require_admin(x_vericlaim_role: Annotated[str | None, Header()] = None) -> None:
    """Let the request through only when the chosen role is admin (403 otherwise)."""
    if x_vericlaim_role != "admin":
        raise HTTPException(status_code=403, detail="only the Admin role can do this")


router = APIRouter(prefix="/admin", tags=["admin"])
AdminOnly = [Depends(require_admin)]


# --------------------------------------------------------------------------- answers


class LastRun(BaseModel):
    """The last run of one agent on one claim."""

    status: str
    evidence_count: int
    ran_at: datetime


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


@router.get("/claims", response_model=list[AdminClaimRow])
def list_claims(session: SessionDep, status: str | None = None) -> list[AdminClaimRow]:
    """Every claim, newest first, with its step 1 result, its number of records and the last run of each agent."""
    stmt = select(ClaimRow).order_by(ClaimRow.created_at.desc(), ClaimRow.claim_id.desc())
    if status:
        stmt = stmt.where(ClaimRow.status == status)
    claims = list(session.scalars(stmt))
    counts = dict(session.execute(select(EvidenceRow.claim_id, func.count()).group_by(EvidenceRow.claim_id)).all())
    last: dict[str, dict[str, LastRun]] = {}
    for run in session.scalars(select(AgentRunRow).order_by(AgentRunRow.run_id)):
        last.setdefault(run.claim_id, {})[run.agent] = LastRun(status=run.status, evidence_count=run.evidence_count,
                                                               ran_at=run.ran_at)
    return [
        AdminClaimRow(claim_id=c.claim_id, policy_id=c.policy_id, incident_date=c.incident_date,
                      incident_type=c.incident_type, estimated_amount_eur=c.estimated_amount_eur, status=c.status,
                      error_state=c.error_state, missing_documents=list(c.missing_documents),
                      file_count=len(c.attachments), evidence_count=counts.get(c.claim_id, 0),
                      last_runs=last.get(c.claim_id, {}), created_at=c.created_at)
        for c in claims
    ]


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
                       quality=stored[p].quality, note=stored[p].quality_note, size_bytes=stored[p].size_bytes)
             if p in stored else AdminFile(path=p, stored=False) for p in c.attachments]
    policy = session.get(PolicyRow, c.policy_id) if c.policy_id else None
    return AdminClaim(claim_id=c.claim_id, policy_id=c.policy_id, incident_date=c.incident_date,
                      incident_type=c.incident_type, incident_location=c.incident_location,
                      description=c.incident_description, estimated_amount_eur=c.estimated_amount_eur,
                      reported_by=c.reported_by, status=c.status, error_state=c.error_state,
                      validation_errors=c.validation_errors, missing_documents=list(c.missing_documents),
                      files=files, policy=_policy_out(policy) if policy else None, created_at=c.created_at)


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


_one_run_at_a_time = threading.Lock()  # the models are shared: runs started from the workspace wait for each other


@lru_cache
def image_models() -> tuple[YoloDamageDetector, YoloPanelLocator]:
    """The damage and parts models, created once and kept loaded between runs."""
    settings = get_settings()
    return YoloDamageDetector(settings.damage_model_path), YoloPanelLocator(settings.panel_model_path)


def rerun_image_agent(claim_id: str) -> None:
    """Run the image agent on one claim, as `vericlaim-analyse --claim` does."""
    with _one_run_at_a_time, new_session() as session:
        claim = session.get(ClaimRow, claim_id)
        if claim is not None:
            detector, locator = image_models()
            run_image_agent(session, claim, detector, AgentConfig.from_settings(get_settings()), locator)


def rerun_document_agent(claim_id: str) -> None:
    """Read the documents of one claim again, as `vericlaim-extract --claim --force` does."""
    settings = get_settings()
    with _one_run_at_a_time, new_session() as session:
        extract_claim(session, claim_id, OllamaClient(settings), settings, force=True)


@router.post("/claims/{claim_id}/rerun", status_code=202, dependencies=AdminOnly)
def rerun_agent(claim_id: str, agent: Literal["image", "document"], session: SessionDep,
                background: BackgroundTasks) -> dict[str, str]:
    """Start one agent on one claim. The answer comes at once; the run then appears in the claim's agent runs."""
    _claim_or_404(session, claim_id)
    background.add_task(rerun_image_agent if agent == "image" else rerun_document_agent, claim_id)
    return {"claim_id": claim_id, "agent": agent, "status": "started"}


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
    """After a reset: the image agent on every claim that passed step 1, then the documents of every claim, as
    `vericlaim-analyse` and `vericlaim-extract` do. A missing model only gives error runs.
    """
    settings = get_settings()
    with _one_run_at_a_time, new_session() as session:
        detector, locator = image_models()
        config = AgentConfig.from_settings(settings)
        for claim in claims_to_analyse(session):
            run_image_agent(session, claim, detector, config, locator)
        client = OllamaClient(settings)
        for claim_id in list(session.scalars(select(ClaimRow.claim_id).order_by(ClaimRow.claim_id))):
            extract_claim(session, claim_id, client, settings)
        client.unload()


@router.post("/reset-demo", status_code=202, dependencies=AdminOnly)
def reset_demo(background: BackgroundTasks) -> dict[str, Any]:
    """Delete every table and load the 4 synthetic claims, the 4 policies and contract version 1 again, then run
    the agents on them in the background. Claims sent from the portal are deleted too (their files stay on disk).
    Refused with 409 while an agent is running, so no run writes into tables that are being dropped.
    """
    if not _one_run_at_a_time.acquire(timeout=5):
        raise HTTPException(status_code=409, detail="an agent is still running: try again when it has finished")
    try:
        init_db(reset=True)
        with new_session() as session:
            rows = load_dataset(session, get_settings())
    finally:
        _one_run_at_a_time.release()
    background.add_task(run_agents_on_every_claim)
    return {"claims": [r.claim_id for r in rows], "agents": "started"}
