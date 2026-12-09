"""One durable worker per process. PostgreSQL session locks release on worker death."""

import asyncio
import logging
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from ..decisions import Decision
from ..telemetry import span
from ..investigation.records import automated
from time import monotonic, sleep

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from ..db import DecisionRecord, ProcessingJob, Snapshot, engine, load_attachment
from ..fraud.api import analyze
from ..models import EvidenceStore
from ..policy.api import coverage_report
from ..policy.coverage import Scenario
from .arbiter_service import request_decision
from .audit import packet
from .blind import RECEIPT, audit_decision
from .extract import Limits, extract_assets
from .jobs import event

log = logging.getLogger(__name__)


def checkpoint(db, job, results):
    prior = job.extraction or {}
    observations = [
        e
        for e in prior.get("store", {}).get("evidences", [])
        if e["evidence_id"] != RECEIPT
    ]
    agents = list(prior.get("agents", []))
    for r in results:
        agents.append({k: v for k, v in r.items() if k != "evidences"})
        for e in r["evidences"]:
            e["attributes"].update(owner_claim_id=job.claim_id, asset_id=r["asset_id"])
            observations.append(e)
    observations.append(
        {
            "evidence_id": RECEIPT,
            "claim": f"Intake recorded {len(agents)} attachment processing results.",
            "source_type": "form",
            "source_ref": f"intake/{job.job_id}#manifest",
            "confidence": 1,
            "attributes": {
                "field": "processing_receipt",
                "value": agents,
                "owner_claim_id": job.claim_id,
                "extraction_method": "intake_inventory",
            },
        }
    )
    store = EvidenceStore(
        claim_id=job.claim_id,
        domain="auto",
        evidences=observations,
        fraud={"score": 0, "signals": []},
        consistency={"status": "consistent", "issues": []},
    )
    payload = store.model_dump(mode="json", exclude_none=True)
    job.extraction = {"store": payload, "agents": agents}
    snapshot = db.get(Snapshot, job.claim_id)
    if snapshot is None:
        db.add(Snapshot(claim_id=job.claim_id, payload=payload))
    else:
        snapshot.payload = payload
        snapshot.history_indexed = False
    db.commit()


def obtain_decision(admitted):
    if path := os.getenv("ARBITER_SOCKET"):
        return Decision.model_validate_json(request_decision(path, admitted))
    # Standalone Python mode also launches a fresh interpreter without inherited credentials.
    with TemporaryDirectory() as directory:
        response = subprocess.run(
            [sys.executable, "-m", "claimshield.pipeline.replay"],
            cwd=directory,
            env={"PYTHONPATH": str(Path(__file__).resolve().parents[2])},
            input=admitted.model_dump_json(),
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
    return Decision.model_validate_json(response.stdout)


def execute(db, job):
    start = monotonic()
    job.runs += 1
    job.status = "running"
    event(db, job, "attachment_validation", 5)
    processed = {a["asset_id"] for a in (job.extraction or {}).get("agents", [])}
    pending = [a for a in job.manifest if a["asset_id"] not in processed]
    if pending or job.extraction is None:
        event(db, job, "classified", 10, count=len(job.manifest))
        done = 0

        def completed(r):
            nonlocal done
            done += 1
            event(
                db,
                job,
                "extraction",
                10 + int(35 * done / len(pending)),
                r["duration_ms"],
                agent={k: v for k, v in r.items() if k != "evidences"},
            )

        results = asyncio.run(
            extract_assets(
                job.claim_id,
                pending,
                Limits.configured(),
                load=lambda asset: load_attachment(db, job.claim_id, asset),
                completed=completed,
            )
        )
        checkpoint(db, job, results)
    event(
        db,
        job,
        "evidence_validated",
        48,
        (monotonic() - start) * 1000,
        checkpoint_hits=dict(
            Counter(
                a["source_type"] for a in job.manifest if a["asset_id"] in processed
            )
        ),
    )
    start_stage = monotonic()
    with span(agent="policy"):
        coverage = coverage_report(job.claim_id, db, Scenario(), False)
    event(
        db,
        job,
        "policy_assessed",
        63,
        (monotonic() - start_stage) * 1000,
        mode=coverage["mode"],
        embedding_calls=coverage["embedding_calls"],
    )
    start_stage = monotonic()
    with span(agent="fraud"):
        risk = analyze(db, job.claim_id).report
    event(
        db,
        job,
        "risk_assessed",
        78,
        (monotonic() - start_stage) * 1000,
        semantic_status=risk["semantic_status"],
        cache_hit=db.info.pop("fraud_cache_hit", False),
        generation_calls=risk["generation_calls"],
        embedding_calls=risk["embedding_calls"],
    )
    start_stage = monotonic()
    admitted = packet(db, job, coverage, risk)
    event(db, job, "support_audited", 87, (monotonic() - start_stage) * 1000)
    start_stage = monotonic()
    decision = obtain_decision(admitted)
    audit_decision(admitted, decision)
    event(db, job, "arbitrated", 95, (monotonic() - start_stage) * 1000)
    payload = decision.model_dump(mode="json")
    evidence = admitted.model_dump(mode="json", exclude_none=False)
    db.merge(
        DecisionRecord(
            claim_id=job.claim_id,
            job_id=job.job_id,
            payload=payload,
            evidence_store=evidence,
        )
    )
    automated(db, job, payload, evidence)
    job.status = "completed"
    event(db, job, "completed", 100, (monotonic() - start) * 1000)


def run_one(bind):
    with bind.connect() as lock, Session(bind, expire_on_commit=False) as db:
        candidates = list(
            db.scalars(
                select(ProcessingJob.job_id)
                .where(ProcessingJob.status.in_(["queued", "running"]))
                .order_by(ProcessingJob.job_id)
            )
        )
        for jid in candidates:
            if not lock.scalar(
                text("SELECT pg_try_advisory_lock(hashtextextended(:id, 4))"),
                {"id": jid},
            ):
                continue
            lock.commit()
            try:
                job = db.get(ProcessingJob, jid)
                if job.status not in {"queued", "running"}:
                    continue
                try:
                    with span(
                        job_id=jid,
                        claim_id=job.claim_id,
                        agent="pipeline",
                        trace_id=job.events[-1].get("trace_id") or jid,
                    ):
                        execute(db, job)
                except Exception as exc:
                    db.rollback()
                    job = db.get(ProcessingJob, jid)
                    job.status = "failed"
                    error = (
                        "validation_failed"
                        if isinstance(exc, (ValueError, HTTPException))
                        else "processing_failed"
                    )
                    log.warning("Job %s failed (%s)", jid, type(exc).__name__)
                    event(
                        db,
                        job,
                        "error",
                        job.events[-1]["progress"],
                        error=error,
                        failure_type=type(exc).__name__,
                        failed_after=job.events[-1]["stage"],
                    )
                return True
            finally:
                lock.execute(
                    text("SELECT pg_advisory_unlock(hashtextextended(:id, 4))"),
                    {"id": jid},
                )
                lock.commit()
    return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)
    while True:
        try:
            if not run_one(engine()):
                sleep(0.25)
        except OperationalError:
            log.warning("Worker awaiting PostgreSQL")
            sleep(2)
