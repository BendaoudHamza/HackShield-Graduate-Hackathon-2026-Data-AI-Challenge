from typing import Annotated, Literal
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from pydantic import Field

from ..db import DecisionVersion, InvestigationEvent, session
from ..intake import add_files
from ..models import Identifier, Model, Text
from ..policy.api import coverage_report
from .simulation import Correction, checked_scenario
from ..pipeline.jobs import event
from .access import identity, authorize
from .records import latest, locked, context, audit
from .language import Language, compose_letter, category
from .chat import Question, answer

router = APIRouter(prefix="/api/v1", tags=["investigation workflow"])
Database = Annotated[Session, Depends(session)]
User = Annotated[tuple, Depends(identity)]
Action = Literal["approve", "decline", "request_evidence", "escalate"]
Document = Literal[
    "policy_id",
    "applicable_policy",
    "incident_description",
    "incident_type",
    "incident_date",
    "vehicle_damage",
    "repair_amount_eur",
    "policy_clause",
]


class Review(Model):
    expected_version: int = Field(ge=1)
    action: Action
    justification: Text
    citations: list[Text] = Field(min_length=1, max_length=200)
    requested_fields: list[Document] = Field(default_factory=list)


def summary(row):
    return {
        "claim_id": row.claim_id,
        "version": row.version,
        "evidence_version": row.evidence_version,
        "job_id": row.job_id,
        "actor": row.actor,
        "action": row.action,
        "at": row.created_at,
        "detail": row.detail,
    }


@router.get("/reviews/queue")
def queue(db: Database, user: User):
    _, grant = user
    query = (
        select(DecisionVersion)
        .distinct(DecisionVersion.claim_id)
        .order_by(DecisionVersion.claim_id, DecisionVersion.version.desc())
    )
    if "*" not in grant.claims:
        query = query.where(DecisionVersion.claim_id.in_(grant.claims))
    rows = []
    for row in db.scalars(query):
        d = (
            row.detail.get("decision")
            or db.get(DecisionVersion, (row.claim_id, row.evidence_version)).detail[
                "decision"
            ]
        )
        if row.action in ("approve", "decline") or (
            row.action == "automated" and not d["needs_human_review"]
        ):
            continue
        high = row.action == "escalate" or d["route"] == "fraud_review"
        rows.append(
            {
                "claim_id": row.claim_id,
                "version": row.version,
                "priority": "high" if high else "normal",
                "reason": row.detail.get("justification", d["explanation"]),
                "action": row.action,
            }
        )
    return sorted(rows, key=lambda r: (r["priority"] != "high", r["claim_id"]))


@router.get("/claims/{claim_id}/review")
def disposition(claim_id: Identifier, db: Database, user: User):
    authorize(user, claim_id)
    row, store, d = context(db, claim_id)
    kind = category(row, d)
    return {
        **summary(row),
        "disposition": kind,
        "automated_recommendation": d,
        "eligible_amount_eur": store.coverage_finding.calculation.get(
            "eligible_amount_eur"
        )
        if kind == "covered"
        else None,
    }


@router.post("/claims/{claim_id}/review", status_code=201)
def review(claim_id: Identifier, body: Review, db: Database, user: User):
    actor = authorize(user, claim_id, True)
    row, job = locked(db, claim_id, body.expected_version)
    _, store, _ = context(db, claim_id, row.version)

    def reject(reason):
        audit(
            db,
            claim_id,
            actor,
            "review_rejected",
            {"action": body.action, "reason": reason},
            row.version,
        )
        db.commit()
        raise HTTPException(422, reason)

    ids = list(dict.fromkeys(body.citations))
    try:
        support = store.resolve(ids)
    except ValueError:
        reject("citation_invalid")
    if body.action in {"approve", "decline"}:
        if not any(
            e.attributes.get("field") == "policy_clause"
            and e.attributes["value"]["clause_id"] != "C-04"
            for e in support
        ) or not any(
            e.source_type != "contract"
            and e.attributes.get("field") != "processing_receipt"
            for e in support
        ):
            reject("contract_and_claim_support_required")
    if body.action == "approve":
        cov = store.coverage_finding
        if (
            cov.decision != "covered"
            or cov.calculation.get("eligible_amount_eur") is None
        ):
            reject("verified_coverage_and_financials_required")
        ids = list(dict.fromkeys(ids + cov.citations))
    if body.action == "request_evidence" and not body.requested_fields:
        reject("requested_fields_required")
    if body.requested_fields and body.action != "request_evidence":
        reject("unexpected_requested_fields")
    item = DecisionVersion(
        claim_id=claim_id,
        version=row.version + 1,
        evidence_version=row.evidence_version,
        job_id=job.job_id,
        action=body.action,
        actor=actor,
        detail={
            "justification": body.justification,
            "citations": ids,
            "requested_fields": body.requested_fields,
        },
    )
    db.add(item)
    audit(
        db,
        claim_id,
        actor,
        "review",
        {"action": body.action, "previous_version": row.version, "citations": ids},
        item.version,
    )
    db.commit()
    return summary(item)


@router.post("/claims/{claim_id}/reprocess", status_code=202)
def reprocess(
    claim_id: Identifier,
    expected_version: Annotated[int, Form(ge=1)],
    files: Annotated[list[UploadFile], File()],
    db: Database,
    user: User,
):
    actor = authorize(user, claim_id, True)
    row, job = locked(db, claim_id, expected_version)
    new = add_files(db, claim_id, files)
    job.manifest = [
        *job.manifest,
        *[a.model_dump(include={"asset_id", "filename", "source_type"}) for a in new],
    ]
    job.status = "queued"
    audit(
        db,
        claim_id,
        actor,
        "new_evidence",
        {"job_id": job.job_id, "assets": [a.asset_id for a in new]},
        row.version,
    )
    event(db, job, "reprocess_queued", 0, previous_version=row.version)
    return {
        "job_id": job.job_id,
        "previous_version": row.version,
        "status": job.status,
        "events_url": f"/api/v1/claims/{claim_id}/events",
    }


@router.get("/claims/{claim_id}/history")
def history(claim_id: Identifier, db: Database, user: User):
    authorize(user, claim_id)
    if not latest(db, claim_id):
        raise HTTPException(404, "decision_version_missing")
    return [
        summary(row)
        for row in db.scalars(
            select(DecisionVersion)
            .where(DecisionVersion.claim_id == claim_id)
            .order_by(DecisionVersion.version)
        )
    ]


@router.get("/claims/{claim_id}/history/{version}/evidence")
def evidence(claim_id: Identifier, version: int, db: Database, user: User):
    authorize(user, claim_id)
    row, store, _ = context(db, claim_id, version)
    return {
        "version": row.version,
        "evidence_version": row.evidence_version,
        "store": store.model_dump(mode="json"),
    }


@router.get("/claims/{claim_id}/audit")
def trail(claim_id: Identifier, db: Database, user: User):
    actor = authorize(user, claim_id)
    events = db.scalars(
        select(InvestigationEvent)
        .where(InvestigationEvent.claim_id == claim_id)
        .order_by(InvestigationEvent.id)
    )
    return [
        {
            "id": e.id,
            "version": e.version,
            "actor": e.actor,
            "at": e.created_at,
            "kind": e.kind,
            "detail": {
                k: v for k, v in e.detail.items() if k in ("validation", "model")
            }
            if e.kind == "chat"
            else e.detail,
        }
        for e in events
    ]


@router.post("/claims/{claim_id}/chat")
def chat(claim_id: Identifier, body: Question, db: Database, user: User):
    actor = authorize(user, claim_id)
    return answer(db, actor, *context(db, claim_id), body)


@router.get("/claims/{claim_id}/chat")
def conversation(claim_id: Identifier, db: Database, user: User):
    actor = authorize(user, claim_id)
    return [
        e.detail
        for e in db.scalars(
            select(InvestigationEvent)
            .where(
                InvestigationEvent.claim_id == claim_id,
                InvestigationEvent.actor == actor,
                InvestigationEvent.kind == "chat",
            )
            .order_by(InvestigationEvent.id)
        )
    ]


@router.get("/claims/{claim_id}/letter")
def customer_letter(
    claim_id: Identifier,
    db: Database,
    user: User,
    language: Language = "en",
    version: int | None = None,
):
    authorize(user, claim_id)
    result = compose_letter(*context(db, claim_id, version), language)
    audit(
        db,
        claim_id,
        user[0],
        "letter_rendered",
        {"language": language, "mode": result["mode"], "model": result["model"]},
        result["version"],
    )
    db.commit()
    return result


@router.post("/claims/{claim_id}/counterfactuals")
def counterfactuals(claim_id: Identifier, body: Correction, db: Database, user: User):
    authorize(user, claim_id)
    row, store, d = context(db, claim_id)
    # Hold the same claim lock as reprocessing while comparing the current extraction checkpoint.
    locked(db, claim_id, row.version)
    report = coverage_report(claim_id, db, checked_scenario(body, store), True)
    projected = report["assessment"]
    projected = (
        projected.model_dump(mode="json")
        if hasattr(projected, "model_dump")
        else projected
    )
    return {
        "version": row.version,
        "baseline": store.coverage_finding.model_dump(mode="json"),
        "baseline_route": d.route,
        "review_action": row.action,
        "blocking_conditions": {
            "missing": d.missing_documents,
            "unreliable_assets": store.unreliable_assets,
            "contradictions": store.consistency.issues,
            "risk_band": store.risk_band,
            "risk_status": store.risk_status,
        },
        "verification_steps": d.counterfactuals,
        "verified_inputs": body.verification_sources,
        "signal_support": [
            {"type": s.type, "evidence_ids": s.evidence_ids}
            for s in store.fraud.signal_details or []
        ],
        "assumptions": report["assumptions"],
        "hypothetical_coverage": projected,
        "hypothetical_evidence": report["evidence_store"],
        "settlement_authorized": False,
    }
