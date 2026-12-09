import os

from fastapi import HTTPException
from sqlalchemy import select
from ..db import (
    Claim,
    DecisionVersion,
    InvestigationEvent,
    ProcessingJob,
    FraudAssessment,
)
from ..pipeline.blind import DecisionStore
from ..decisions import Decision


def latest(db, cid):
    return db.scalar(
        select(DecisionVersion)
        .where(DecisionVersion.claim_id == cid)
        .order_by(DecisionVersion.version.desc())
        .limit(1)
    )


def locked(db, cid, expected):
    if not db.scalar(
        select(Claim.claim_id).where(Claim.claim_id == cid).with_for_update()
    ):
        raise HTTPException(404, "claim_missing")
    row = latest(db, cid)
    if row is None or row.version != expected:
        raise HTTPException(409, "decision_version_conflict")
    job = db.get(ProcessingJob, row.job_id)
    if job.status != "completed":
        raise HTTPException(409, "processing_in_progress")
    return row, job


def context(db, cid, version=None):
    row = (
        latest(db, cid) if version is None else db.get(DecisionVersion, (cid, version))
    )
    if row is None:
        raise HTTPException(404, "decision_version_missing")
    original = db.get(DecisionVersion, (cid, row.evidence_version))
    store = DecisionStore.model_validate(original.evidence)
    decision = Decision.model_validate(original.detail["decision"])
    decision.validate_citations(store)
    if store.claim_id != cid:
        raise ValueError("ownership_invalid")
    return row, store, decision


def audit(db, cid, actor, kind, detail, version=None):
    db.add(
        InvestigationEvent(
            claim_id=cid, actor=actor, kind=kind, version=version, detail=detail
        )
    )


def automated(db, job, payload, store):
    previous = latest(db, job.claim_id)
    version = previous.version + 1 if previous else 1
    risk = db.get(FraudAssessment, job.claim_id)
    info = {
        "decision": payload,
        "rule_version": risk.report["rule_version"],
        "config_digest": risk.report["config_digest"],
        "configured_models": {
            k: os.getenv(k)
            for k in ("GEMINI_MODEL", "GEMINI_FALLBACK_MODEL", "GEMINI_EMBEDDING_MODEL")
        },
        "history_matches": historical_support(risk.graph, job.claim_id),
    }
    db.add(
        DecisionVersion(
            claim_id=job.claim_id,
            version=version,
            evidence_version=version,
            job_id=job.job_id,
            actor="pipeline",
            action="automated",
            detail=info,
            evidence=store,
        )
    )
    audit(
        db,
        job.claim_id,
        "pipeline",
        "decision_published",
        {"job_id": job.job_id},
        version,
    )


def historical_support(graph, cid):
    nodes = {n["id"]: n["data"] for n in graph["nodes"]}
    matches = []
    for edge in graph["edges"]:
        a, b = nodes[edge["source"]], nodes[edge["target"]]
        if (
            edge["label"] == "matches"
            and a.get("claim_id") == cid
            and b.get("claim_id") != cid
            and a.get("evidence_id")
        ):
            matches.append(a["evidence_id"])
    return sorted(set(matches))
