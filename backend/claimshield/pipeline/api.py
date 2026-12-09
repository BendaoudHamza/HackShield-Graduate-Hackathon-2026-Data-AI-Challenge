import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import Claim, DecisionRecord, ProcessingJob, session
from ..decisions import Decision
from ..models import Identifier
from .jobs import enqueue

router = APIRouter(prefix="/api/v1/claims", tags=["processing"])
Database = Annotated[Session, Depends(session)]


@router.post("/{claim_id}/process", status_code=202)
def process(
    claim_id: Identifier, db: Database, response: Response, retry: bool = False
):
    job = enqueue(db, claim_id, retry)
    if job.status in {"completed", "failed"}:
        response.status_code = 200
    return {
        "claim_id": claim_id,
        "job_id": job.job_id,
        "status": job.status,
        "events_url": f"/api/v1/claims/{claim_id}/events",
    }


@router.get("/{claim_id}/decision")
def decision(claim_id: Identifier, db: Database) -> Decision:
    record = db.get(DecisionRecord, claim_id)
    if record is None:
        if db.get(Claim, claim_id) is None:
            raise HTTPException(404, "claim_missing")
        if (
            db.scalar(
                select(ProcessingJob.status).where(ProcessingJob.claim_id == claim_id)
            )
            == "failed"
        ):
            raise HTTPException(409, "processing_failed")
        raise HTTPException(404, "decision_pending")
    return Decision.model_validate(record.payload)


@router.get("/{claim_id}/events")
def timeline(
    claim_id: Identifier,
    request: Request,
    db: Database,
    last_event_id: Annotated[int, Header(ge=0)] = 0,
):
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.claim_id == claim_id))
    if job is None:
        raise HTTPException(404, "job_missing")
    bind, jid = db.get_bind(), job.job_id
    db.close()

    def poll():
        with Session(bind) as reader:
            row = reader.get(ProcessingJob, jid)
            return row.events, row.status

    async def stream():
        cursor = last_event_id
        ticks = 0
        while not await request.is_disconnected():
            rows, status = await asyncio.to_thread(poll)
            for row in rows[cursor:]:
                yield f"id: {row['id']}\nevent: {row['stage']}\ndata: {json.dumps(row)}\n\n"
                cursor = row["id"]
            if status in {"completed", "failed"}:
                return
            if ticks % 40 == 0:
                yield ": heartbeat\n\n"
            ticks += 1
            await asyncio.sleep(0.25)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
