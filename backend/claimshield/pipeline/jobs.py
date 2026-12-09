from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from ..db import Attachment, Claim, ProcessingJob, Snapshot
from ..intake import MEDIA
from .. import telemetry


def event(db, job, stage, progress, duration_ms=0, **detail):
    row = {
        "id": len(job.events) + 1,
        "job_id": job.job_id,
        "claim_id": job.claim_id,
        "stage": stage,
        "trace_id": telemetry.scope.get().get("trace_id", job.job_id),
        "progress": progress,
        "status": job.status,
        "at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": round(duration_ms, 2),
        **detail,
    }
    job.events = [*job.events, row]
    if stage == "error" or (
        stage == "extraction" and detail["agent"]["status"] != "success"
    ):
        from ..investigation.records import audit, latest

        current = latest(db, job.claim_id)
        audit(
            db,
            job.claim_id,
            "pipeline",
            stage,
            {"job_id": job.job_id, "attempt": job.runs, **detail},
            current.version if current else None,
        )
    db.commit()
    telemetry.log(
        "job_stage",
        job_id=job.job_id,
        claim_id=job.claim_id,
        stage=stage,
        status=job.status,
        trace_id=row["trace_id"],
    )
    return row


def enqueue(db, claim_id, retry=False):
    if not db.scalar(
        select(Claim.claim_id).where(Claim.claim_id == claim_id).with_for_update()
    ):
        raise HTTPException(404, "claim_missing")
    job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.claim_id == claim_id)
        .with_for_update()
    )
    if job:
        if retry and job.status == "failed":
            job.status = "queued"
            event(db, job, "retry_queued", 0)
        return job
    if db.get(Snapshot, claim_id):
        raise HTTPException(409, "existing_external_snapshot")
    files = db.scalars(
        select(Attachment)
        .where(Attachment.claim_id == claim_id)
        .order_by(Attachment.asset_id)
    ).all()
    manifest = []
    for a in files:
        source = MEDIA.get(a.content_type)
        if source is None or a.source_type != source:
            raise HTTPException(422, "invalid_attachment_classification")
        manifest.append(
            {"asset_id": a.asset_id, "filename": a.filename, "source_type": source}
        )
    job = ProcessingJob(
        job_id=uuid4().hex,
        claim_id=claim_id,
        status="queued",
        manifest=manifest,
        events=[],
    )
    db.add(job)
    event(db, job, "queued", 0)
    return job
