from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.orm import Session

from .db import Claim, ProcessingJob, Snapshot, session
from .http import bind_trace, BodyLimit, invalid_storage_value, request_log, storage_unavailable, validation_error
from .intake import ensure_claim, router
from .models import EvidenceStore
from .policy.api import router as policy_router
from .fraud.api import router as fraud_router
from .pipeline.api import router as pipeline_router
from .investigation.access import identity, legacy_access
from .investigation.api import router as investigation_router
from .operations import router as operations_router

app = FastAPI(title="ClaimShield AI", version="0.1.0",dependencies=[Depends(bind_trace)])
app.include_router(router, dependencies=[Depends(legacy_access)])
app.include_router(policy_router, dependencies=[Depends(legacy_access)])
app.include_router(fraud_router, dependencies=[Depends(legacy_access)])
app.include_router(pipeline_router, dependencies=[Depends(legacy_access)])
app.include_router(investigation_router, dependencies=[Depends(identity)])
app.include_router(operations_router)
app.add_middleware(BodyLimit)
app.middleware("http")(request_log)
app.add_exception_handler(RequestValidationError, validation_error)
app.add_exception_handler(OperationalError, storage_unavailable)
app.add_exception_handler(DataError, invalid_storage_value)
Database = Annotated[Session, Depends(session)]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/v1/evidence-stores/{claim_id}", response_model_exclude_none=True, dependencies=[Depends(legacy_access)])
def get_store(claim_id: str, db: Database) -> EvidenceStore:
    record = db.get(Snapshot, claim_id)
    if record is None:
        raise HTTPException(404, "evidence_store_missing")
    return EvidenceStore.model_validate(record.payload)


@app.post("/v1/evidence-stores", status_code=201, response_model_exclude_none=True,
          dependencies=[Depends(legacy_access)], responses={200: {"model": EvidenceStore}, 409: {"description": "Conflicting snapshot"}})
def create_store(store: EvidenceStore, response: Response, db: Database) -> EvidenceStore:
    payload = store.model_dump(mode="json", exclude_none=True)
    ensure_claim(db, store.claim_id, store.domain)
    db.scalar(select(Claim.claim_id).where(Claim.claim_id==store.claim_id).with_for_update())
    if db.scalar(select(ProcessingJob.job_id).where(ProcessingJob.claim_id==store.claim_id)):
        raise HTTPException(409, "processing_manifest_sealed")
    statement = insert(Snapshot).values(claim_id=store.claim_id, payload=payload)
    created = db.scalar(statement.on_conflict_do_nothing().returning(Snapshot.claim_id))
    if created is None:
        if get_store(store.claim_id, db) != store:
            raise HTTPException(409, "evidence_store_conflict")
        response.status_code = 200
    db.commit()
    return store

from .portal.api import router as portal_router

app.include_router(portal_router)
