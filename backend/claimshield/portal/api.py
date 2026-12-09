"""Role-scoped views over the existing claims, review and operational services."""

from datetime import date
from decimal import Decimal
from io import BytesIO
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import Depends, File, Form, Header, HTTPException, Request, Response, UploadFile
from pydantic import Field
from sqlalchemy import delete, select

from .auth import (
    Database,
    User,
    Role,
    Password,
    Username,
    NewAccount,
    audit,
    create,
    hash_password,
    public,
    require,
    router,
)
from .. import intake
from ..pipeline import api as pipeline
from ..db import (
    Attachment,
    Claim,
    FraudAssessment,
    InvestigationEvent,
    PortalAccount,
    PortalAudit,
    PortalCase,
    PortalSession,
    ProcessingJob,
)
from ..intake import add_files
from ..models import Model
from ..investigation import api as investigation
from ..investigation.chat import Question
from ..investigation.language import Language, category, letter
from ..investigation.records import context, latest, locked
from ..operations import analytics
from ..pipeline.jobs import enqueue


def scoped(user, db):
    q = select(Claim.claim_id)
    if user.role != "admin":
        key = (
            PortalCase.customer if user.role == "customer" else PortalCase.investigator
        )
        q = q.join(PortalCase).where(key == user.username)
    return list(db.scalars(q.order_by(Claim.claim_id.desc())))


def case(user, db, cid):
    c = db.get(PortalCase, cid)
    if user.role == "admin" and db.get(Claim, cid):
        return c
    if (
        not c
        or (c.customer if user.role == "customer" else c.investigator) != user.username
    ):
        raise HTTPException(404, "claim_unavailable")
    return c


def grant(user, ids):
    return user.username, SimpleNamespace(claims=ids, reviewer=user.role != "customer")


@router.post("/accounts", status_code=201)
def add_account(body: NewAccount, user: User, db: Database):
    require(user, "admin", "investigator")
    if user.role == "investigator" and body.role != "customer":
        raise HTTPException(403, "customer_role_required")
    return create(
        db, body, user.username, user.username if user.role == "investigator" else None
    )


class Edit(Model):
    active: bool | None = None
    password: Password | None = None
    role: Role | None = None
    manager: Username | None = None


def account(db, username, role):
    obj = db.get(PortalAccount, username)
    if not obj or not obj.active or obj.role != role:
        raise HTTPException(422, "invalid_" + role)
    return obj


@router.patch("/accounts/{username}")
def edit(username: Username, body: Edit, user: User, db: Database):
    require(user, "admin")
    a = db.get(PortalAccount, username, with_for_update=True)
    if not a:
        raise HTTPException(404, "account_missing")
    if a.username == user.username and (
        body.active is False or body.role not in (None, "admin")
    ):
        raise HTTPException(409, "cannot_remove_own_admin_access")
    if body.role and body.role != a.role:
        assigned = db.scalar(
            select(PortalCase.claim_id)
            .where(
                (PortalCase.customer == username)
                | (PortalCase.investigator == username)
            )
            .limit(1)
        )
        managed = db.scalar(
            select(PortalAccount.username)
            .where(PortalAccount.manager == username)
            .limit(1)
        )
        if assigned or managed:
            raise HTTPException(409, "reassign_before_role_change")
        a.role = body.role
        a.manager = None
    if "manager" in body.model_fields_set:
        if a.role != "customer":
            raise HTTPException(422, "customer_role_required")
        a.manager = (
            account(db, body.manager, "investigator").username if body.manager else None
        )
    if body.password:
        a.password_hash = hash_password(body.password)
        a.failed, a.locked_until = 0, None
    if body.active is not None:
        a.active = body.active
    db.execute(delete(PortalSession).where(PortalSession.username == username))
    for field in sorted(body.model_fields_set):
        audit(db, user.username, "account_" + field + "_updated", username)
    db.commit()
    return public(a)


class Assignment(Model):
    customer: Username | None
    investigator: Username | None


@router.put("/claims/{cid}/assignment")
def assign(cid: str, body: Assignment, user: User, db: Database):
    require(user, "admin")
    if not db.get(Claim, cid, with_for_update=True):
        raise HTTPException(404, "claim_missing")
    c = db.get(PortalCase, cid) or PortalCase(claim_id=cid, title="Motor claim")
    for role, name in body.model_dump().items():
        if name:
            account(db, name, role)
        setattr(c, role, name)
    db.add(c)
    audit(db, user.username, "assignment_updated", cid)
    db.commit()
    return {"saved": True}


def summary(db, cid):
    c = db.get(PortalCase, cid)
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.claim_id == cid))
    row = latest(db, cid)
    status = job.status if job else "received"
    version = row.version if row else None
    amount = None
    requested = []
    if row and status == "completed":
        row, store, d = context(db, cid)
        status = category(row, d)
        if status == "covered":
            amount = store.coverage_finding.calculation.get("eligible_amount_eur")
        if status == "missing":
            requested = row.detail.get("requested_fields") or d.missing_documents
    return dict(
        id=cid,
        title=c.title if c else "Motor claim",
        status=status,
        version=version,
        amount=amount,
        requested=requested,
        created=c.created if c else None,
    )


@router.get("/dashboard")
def dashboard(user: User, db: Database):
    ids = scoped(user, db)
    claims = [summary(db, cid) for cid in ids]
    result = {"claims": claims, "user": public(user)}
    if user.role == "customer":
        return result
    accounts = select(PortalAccount).order_by(PortalAccount.username)
    if user.role == "investigator":
        customers = select(PortalCase.customer).where(
            PortalCase.investigator == user.username
        )
        accounts = accounts.where(
            (PortalAccount.manager == user.username)
            | (PortalAccount.username.in_(customers))
        )
    result["accounts"] = [public(a) for a in db.scalars(accounts)]
    for item in claims:
        c = db.get(PortalCase, item["id"])
        item.update(
            customer=c.customer if c else None,
            investigator=c.investigator if c else None,
        )
    result["analytics"] = analytics(
        db=db, user=grant(user, ["*"] if user.role == "admin" else ids)
    )
    if user.role == "admin":
        rows = db.scalars(
            select(PortalAudit).order_by(PortalAudit.id.desc()).limit(100)
        )
        events = [
            dict(actor=r.actor, action=r.action, subject=r.subject, at=r.created)
            for r in rows
        ]
        for e in db.scalars(
            select(InvestigationEvent).order_by(InvestigationEvent.id.desc()).limit(100)
        ):
            events.append(
                dict(actor=e.actor, action=e.kind, subject=e.claim_id, at=e.created_at)
            )
        result["audit"] = sorted(events, key=lambda e: e["at"], reverse=True)[:100]
    return result


@router.post("/claims", status_code=201)
def submit(
    user: User,
    db: Database,
    policy_id: Annotated[str, Form(min_length=1, max_length=128)],
    incident_date: Annotated[date, Form()],
    incident_type: Annotated[str, Form(min_length=1, max_length=100)],
    description: Annotated[str, Form(min_length=1, max_length=1500)],
    files: Annotated[list[UploadFile] | None, File()] = None,
    estimated_amount_eur: Annotated[
        Decimal | None, Form(ge=0, max_digits=13, decimal_places=2)
    ] = None,
    registration: Annotated[str | None, Form(max_length=40)] = None,
):
    require(user, "customer")
    cid = "CLM-" + uuid4().hex[:16].upper()
    db.add(Claim(claim_id=cid, domain="auto"))
    db.flush()
    db.add(
        PortalCase(
            claim_id=cid,
            customer=user.username,
            investigator=user.manager,
            title=incident_type + " claim",
        )
    )
    form = dict(
        claim_id=cid,
        policy_id=policy_id,
        incident_date=incident_date.isoformat(),
        incident_type=incident_type,
        incident_description=description,
    )
    if estimated_amount_eur is not None:
        form["estimated_amount_eur"] = str(estimated_amount_eur)
    if registration:
        form["vehicle"] = {"registration": registration}
    db.add(
        Attachment(
            claim_id=cid,
            asset_id=uuid4().hex,
            filename="declaration.json",
            source_type="form",
            content_type="application/json",
            content=json.dumps(form).encode(),
        )
    )
    add_files(db, cid, files or [])
    enqueue(db, cid)
    return {"id": cid}


@router.post("/claims/{cid}/documents")
def supplement(
    cid: str,
    user: User,
    db: Database,
    expected_version: Annotated[int, Form()],
    files: Annotated[list[UploadFile], File()],
):
    require(user, "customer")
    case(user, db, cid)
    locked(db, cid, expected_version)
    row, _, decision = context(db, cid)
    if category(row, decision) != "missing":
        raise HTTPException(409, "no_outstanding_request")
    return investigation.reprocess(
        cid,
        expected_version,
        files,
        db,
        (user.username, SimpleNamespace(claims=[cid], reviewer=True)),
    )


def visible_evidence(store, user):
    """Keep the local fingerprint observation; hide identifiers from another file."""
    for e in store.evidences:
        if (
            user.role == "investigator"
            and e.attributes.get("field") == "duplicate_image_match"
        ):
            yield e.model_copy(
                update={
                    "claim": "A matching image was reported. Verify the source.",
                    "attributes": {
                        "field": "duplicate_image_match",
                        "value": {"match": True},
                        "extraction_method": e.attributes.get("extraction_method"),
                    },
                }
            )
        else:
            yield e


@router.get("/claims/{cid}")
def detail(cid: str, user: User, db: Database):
    case(user, db, cid)
    result = summary(db, cid)
    if user.role == "customer":
        return result
    result["attachments"] = [
        dict(id=a.asset_id, name=a.filename, type=a.content_type)
        for a in db.scalars(select(Attachment).where(Attachment.claim_id == cid))
    ]
    if result["version"]:
        row, store, d = context(db, cid)
        visible = list(visible_evidence(store, user))
        result.update(
            evidence=visible,
            decision=d,
            risk_band=store.risk_band,
            signals=store.fraud.signal_details,
        )
        risk = db.get(FraudAssessment, cid)
        if risk:
            nodes = [
                n for n in risk.graph["nodes"] if n["data"].get("claim_id", cid) == cid
            ]
            labels = {e.evidence_id: e.claim for e in visible}
            nodes = [
                {**n, "data": {**n["data"], "label": labels[n["data"]["evidence_id"]]}}
                if n["data"].get("evidence_id") in labels
                else n
                for n in nodes
            ]
            keys = {n["id"] for n in nodes}
            result["graph"] = {
                "claim_id": cid,
                "nodes": nodes,
                "edges": [
                    e
                    for e in risk.graph["edges"]
                    if e["source"] in keys and e["target"] in keys
                ],
            }
    return result


@router.get("/claims/{cid}/assets/{asset}")
def asset(cid: str, asset: str, user: User, db: Database):
    require(user, "admin", "investigator")
    case(user, db, cid)
    a = db.get(Attachment, asset)
    if not a or a.claim_id != cid:
        raise HTTPException(404, "asset_missing")
    return Response(
        a.content,
        media_type=a.content_type,
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline; filename*=UTF-8''"
            + quote(a.filename, safe=""),
        },
    )


@router.post("/claims/{cid}/review")
def review(cid: str, body: investigation.Review, user: User, db: Database):
    require(user, "investigator", "admin")
    case(user, db, cid)
    return investigation.review(cid, body, db, grant(user, [cid]))


@router.post("/claims/{cid}/chat")
def chat(cid: str, body: Question, user: User, db: Database):
    require(user, "investigator", "admin")
    case(user, db, cid)
    return investigation.chat(cid, body, db, grant(user, [cid]))


@router.get("/claims/{cid}/letter")
def download(cid: str, user: User, db: Database, language: Language = "en"):
    case(user, db, cid)
    if summary(db, cid)["status"] in ("running", "queued", "failed"):
        raise HTTPException(409, "processing_in_progress")
    row, store, d = context(db, cid)
    body = letter(row, store, d, language)["body"]
    return Response(
        body,
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{cid}-{language}.txt"'},
    )


@router.get("/claims/{cid}/report")
def report(cid: str, user: User, db: Database):
    import pymupdf
    from html import escape

    require(user, "investigator", "admin")
    case(user, db, cid)
    row, store, d = context(db, cid)
    buf = BytesIO()
    with pymupdf.DocumentWriter(buf) as writer:
        story = pymupdf.Story(
            html="<h1>Claim investigation report</h1><p>"
            + escape(cid)
            + "</p><p>Automated recommendation: "
            + escape(d.decision)
            + "</p><p>Current disposition: "
            + escape(category(row, d))
            + "</p><p>"
            + escape(d.explanation)
            + "</p><h2>Evidence</h2>"
            + "".join(
                "<p>" + escape(e.evidence_id + " — " + e.claim) + "</p>"
                for e in visible_evidence(store, user)
            )
        )
        more = True
        while more:
            device = writer.begin_page(pymupdf.paper_rect("a4"))
            more, _ = story.place(pymupdf.Rect(45, 45, 550, 795))
            story.draw(device)
            writer.end_page()
    return Response(
        buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{cid}-report.pdf"'},
    )


@router.get("/evaluation")
def evaluation(user: User):
    require(user, "admin")
    root = Path(
        os.environ.get(
            "PORTAL_EVALUATIONS",
            Path(__file__).resolve().parents[3] / "docs/evaluation",
        )
    )
    result = []
    for mode in ("offline", "provider"):
        p = root / f"phase6-{mode}.json"
        if p.is_file():
            r = json.loads(p.read_text())
            h = r["fraud"]["held_out"]
            result.append(
                dict(
                    mode=mode,
                    cases=h["cases"],
                    abstained=h["abstained"],
                    f1=h["f1"],
                    precision=h["precision"],
                    recall=h["recall"],
                    p95=r["pipeline"]["p95_latency_ms"],
                    accuracy=r["pipeline"]["decision_and_route_accuracy"],
                )
            )
    return result


@router.get("/analytics")
def staff_analytics(user: User, db: Database, claim_id: str | None = None):
    require(user, "investigator", "admin")
    ids = ["*"] if user.role == "admin" else scoped(user, db)
    return analytics(user=grant(user, ids), db=db, claim_id=claim_id)


@router.get("/staff/claims")
def staff_claims(user: User, db: Database):
    require(user, "investigator", "admin")
    return [
        {"claim_id": cid, "label": cid, "origin": "live"} for cid in scoped(user, db)
    ]


@router.get("/staff/reviews/queue")
def staff_queue(user: User, db: Database):
    require(user, "investigator", "admin")
    return investigation.queue(db, grant(user, scoped(user, db)))


@router.get("/staff/claims/{cid}/history/{version}/evidence")
def staff_version_evidence(cid: str, version: int, user: User, db: Database):
    require(user, "investigator", "admin")
    case(user, db, cid)
    row, store, _ = context(db, cid, version)
    packet = store.model_copy(update={"evidences": list(visible_evidence(store, user))})
    return {
        "version": row.version,
        "evidence_version": row.evidence_version,
        "store": packet,
    }


@router.post("/staff/claims", status_code=201)
def staff_create_claim(body: intake.ClaimInput, response: Response, user: User, db: Database):
    require(user, "admin")
    return intake.create_claim(body, response, db)


@router.post("/staff/claims/{cid}/attachments", status_code=201)
def staff_upload(cid: str, files: Annotated[list[UploadFile], File()], user: User, db: Database):
    require(user, "admin")
    return intake.upload(cid, files, db)


@router.post("/staff/claims/{cid}/process", status_code=202)
def staff_process(cid: str, response: Response, user: User, db: Database):
    require(user, "admin")
    return pipeline.process(cid, db, response)


@router.get("/staff/claims/{cid}/events")
def staff_events(cid: str, request: Request, user: User, db: Database, last_event_id: Annotated[int, Header(ge=0)] = 0):
    require(user, "admin", "investigator")
    case(user, db, cid)
    return pipeline.timeline(cid, request, db, last_event_id)


@router.post("/staff/claims/{cid}/chat")
def staff_chat(cid: str, body: Question, user: User, db: Database):
    return chat(cid, body, user, db)


@router.post("/staff/claims/{cid}/counterfactuals")
def staff_simulate(cid: str, body: investigation.Correction, user: User, db: Database):
    require(user, "admin", "investigator")
    case(user, db, cid)
    result = investigation.counterfactuals(cid, body, db, grant(user, [cid]))
    store = result["hypothetical_evidence"]
    result["hypothetical_evidence"] = store.model_copy(update={"evidences": list(visible_evidence(store, user))})
    return result


@router.post("/staff/claims/{cid}/reprocess", status_code=202)
def staff_reprocess(cid: str, expected_version: Annotated[int, Form(ge=1)], files: Annotated[list[UploadFile], File()], user: User, db: Database):
    require(user, "admin", "investigator")
    case(user, db, cid)
    return investigation.reprocess(cid, expected_version, files, db, grant(user, [cid]))


@router.get("/staff/claims/{cid}/letter")
def staff_letter(cid: str, user: User, db: Database, language: Language = "en", version: int | None = None):
    require(user, "admin", "investigator")
    case(user, db, cid)
    return investigation.customer_letter(cid, db, grant(user, [cid]), language, version)


@router.get("/staff/claims/{cid}/{resource}")
def staff_resource(cid: str, resource: str, user: User, db: Database):
    from ..intake import claim_evidence

    require(user, "investigator", "admin")
    case(user, db, cid)
    access = grant(user, [cid])
    if resource == "chat":
        return investigation.conversation(cid, db, access)
    if resource == "audit":
        return investigation.trail(cid, db, access)
    if resource == "history":
        return investigation.history(cid, db, access)
    if resource == "review":
        return investigation.disposition(cid, db, access)
    if resource == "evidence":
        store = claim_evidence(cid, db)
        return store.model_copy(
            update={"evidences": list(visible_evidence(store, user))}
        )
    if resource == "graph":
        graph = detail(cid, user, db).get("graph")
        if graph is not None:
            return graph
    if resource == "fraud":
        risk = db.get(FraudAssessment, cid)
        if risk:
            if user.role == "admin":
                return risk.report
            # The original report can cite historical assets outside the assignment.
            signals = [
                {**s, "historical_evidence": []} for s in risk.report["signal_details"]
            ]
            return {**risk.report, "signal_details": signals}
    raise HTTPException(404, "resource_unavailable")
