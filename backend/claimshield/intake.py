from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .db import Attachment, Claim, Snapshot, session
from .models import EvidenceStore, Identifier, Model, Source

router = APIRouter(prefix="/api/v1/claims", tags=["claims"])
Database = Annotated[Session, Depends(session)]
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_REQUEST_BYTES = 32 * 1024 * 1024
MEDIA = {
    "application/json": "form", "application/pdf": "pdf", "text/plain": "pdf",
    "image/jpeg": "image", "image/png": "image", "image/webp": "image", "image/svg+xml": "image",
    "audio/wav": "audio", "audio/x-wav": "audio", "audio/mpeg": "audio",
    "audio/mp4": "audio", "audio/ogg": "audio", "audio/webm": "audio",
}


class ClaimInput(Model):
    claim_id: Identifier | None = None
    domain: Literal["auto"] = "auto"


class ClaimInfo(Model):
    claim_id: Identifier
    domain: Literal["auto"]


class AttachmentInfo(Model):
    asset_id: Identifier
    claim_id: Identifier
    filename: str
    source_type: Source
    content_type: str
    size_bytes: int


def ensure_claim(db: Session, claim_id: str, domain: str):
    stmt = insert(Claim).values(claim_id=claim_id, domain=domain)
    return db.scalar(stmt.on_conflict_do_nothing().returning(Claim.claim_id))


@router.post("", status_code=201, responses={200: {"model": ClaimInfo}})
def create_claim(body: ClaimInput, response: Response, db: Database) -> ClaimInfo:
    claim_id = body.claim_id or uuid4().hex
    if ensure_claim(db, claim_id, body.domain) is None:
        response.status_code = 200
    db.commit()
    return ClaimInfo(claim_id=claim_id, domain=body.domain)


@router.post("/{claim_id}/attachments", status_code=201)
def upload(claim_id: Identifier, files: Annotated[list[UploadFile], File()], db: Database) -> list[AttachmentInfo]:
    if db.get(Claim, claim_id) is None:
        raise HTTPException(404, "claim_missing")
    output = []
    for file in files:
        filename = file.filename or ""
        if (not filename or filename in {".", ".."} or len(filename) > 255
                or PurePosixPath(filename).name != filename or "\\" in filename
                or any(ord(ch) < 32 for ch in filename)):
            raise HTTPException(422, "invalid_filename")
        media = (file.content_type or "").partition(";")[0].strip().lower()
        if media not in MEDIA:
            raise HTTPException(415, "unsupported_media_type")
        content = file.file.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(413, "attachment_too_large")
        if not content:
            raise HTTPException(422, "empty_attachment")
        attachment = Attachment(asset_id=uuid4().hex, claim_id=claim_id, filename=filename,
                                source_type=MEDIA[media], content_type=media, content=content)
        db.add(attachment)
        output.append(AttachmentInfo(asset_id=attachment.asset_id, claim_id=claim_id, filename=filename,
                                     source_type=attachment.source_type, content_type=media, size_bytes=len(content)))
    db.commit()
    return output


@router.get("/{claim_id}/evidence", response_model_exclude_none=True)
def claim_evidence(claim_id: Identifier, db: Database) -> EvidenceStore:
    if db.get(Claim, claim_id) is None:
        raise HTTPException(404, "claim_missing")
    record = db.get(Snapshot, claim_id)
    if record is None:
        raise HTTPException(404, "evidence_pending")
    return EvidenceStore.model_validate(record.payload)
