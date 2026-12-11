from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.ingestion.pipeline import ingest_claim
from app.repositories.portal_claims import PortalClaims
from app.schemas.portal import ClaimTracking, PortalAttachment, PortalDecision, PortalSubmission, ReviewClaim

router = APIRouter(prefix="/portal", tags=["claim portal"])

_MAX_FILES = 6
_MAX_FILE_SIZE = 5 * 1024 * 1024
_ALLOWED_EXTENSIONS = {".pdf", ".txt", ".png", ".jpeg", ".jpg", ".svg"}


def get_portal_claims(settings: Settings = Depends(get_settings)) -> PortalClaims:
    return PortalClaims(settings.upload_dir or Path("uploads"))


@router.post("/claims", response_model=ClaimTracking, status_code=201)
def submit_claim(
    policy_id: Annotated[str, Form()],
    incident_type: Annotated[str, Form()],
    incident_date: Annotated[str, Form()],
    description: Annotated[str, Form()],
    estimated_amount_eur: Annotated[str, Form()],
    attachments: Annotated[list[UploadFile], File()] = [],
    repository: PortalClaims = Depends(get_portal_claims),
) -> ReviewClaim:
    try:
        submission = PortalSubmission(
            policy_id=policy_id, incident_type=incident_type, incident_date=incident_date,
            description=description, estimated_amount_eur=estimated_amount_eur,
        )
    except ValidationError as exc:
        raise HTTPException(422, "Vérifiez les champs de la déclaration.") from exc

    files = attachments
    if len(files) > _MAX_FILES:
        raise HTTPException(422, f"Ajoutez au maximum {_MAX_FILES} pièces jointes.")
    claim_id = f"VC-{uuid4().hex[:16].upper()}"
    with TemporaryDirectory(dir=repository.path.parent) as staging_dir:
        staging = Path(staging_dir)
        staged_files = {}
        for number, upload in enumerate(files, 1):
            name = upload.filename or ""
            extension = Path(name).suffix.lower()
            if (
                len(name) > 180 or not name.isprintable()
                or "/" in name or "\\" in name or extension not in _ALLOWED_EXTENSIONS
            ):
                raise HTTPException(422, "Formats acceptés : PDF, TXT, JPG, PNG et SVG.")
            data = upload.file.read(_MAX_FILE_SIZE + 1)
            if len(data) > _MAX_FILE_SIZE:
                raise HTTPException(413, f"{name} dépasse la limite de 5 Mo.")
            reference = f"{number}{extension}"
            (staging / reference).write_bytes(data)
            staged_files[reference] = (number, name, data)

        raw_claim = {
            "claim_id": claim_id,
            "policy_id": submission.policy_id,
            "incident": {
                "type": submission.incident_type,
                "date": submission.incident_date.isoformat(),
                "description": submission.description,
            },
            "estimated_amount_eur": submission.estimated_amount_eur,
            "attachments": list(staged_files),
        }
        result = ingest_claim(raw_claim, staging, staging)
        if result.status != "success":
            invalid_files = [
                staged_files[error.source_ref][1] for error in result.errors
                if error.source_ref in staged_files
            ]
            detail = ", ".join(invalid_files)
            raise HTTPException(422, f"Impossible de valider les pièces : {detail}." if detail else "Dossier invalide.")

        persisted_files = []
        for attachment in result.attachments:
            number, name, data = staged_files[attachment.source_ref]
            persisted_files.append((
                PortalAttachment(id=number, name=name, category=attachment.classification.category, size=len(data)),
                data,
            ))

    claim = ReviewClaim(
        claim_id=claim_id, status="in_review", created_at=datetime.now(timezone.utc),
        submission=submission, attachments=[item for item, _ in persisted_files],
    )
    repository.create(claim, persisted_files)
    return claim


@router.get("/claims/{claim_id}", response_model=ClaimTracking)
def track_claim(claim_id: str, repository: PortalClaims = Depends(get_portal_claims)) -> ReviewClaim:
    claim = repository.get(claim_id.upper())
    if claim is None:
        raise HTTPException(404, "Aucun dossier ne correspond à cette référence.")
    return claim


@router.get("/reviews", response_model=list[ReviewClaim])
def list_reviews(repository: PortalClaims = Depends(get_portal_claims)) -> list[ReviewClaim]:
    return repository.list()


@router.post("/reviews/{claim_id}/decision", response_model=ReviewClaim)
def decide_claim(
    claim_id: str, decision: PortalDecision, repository: PortalClaims = Depends(get_portal_claims),
) -> ReviewClaim:
    claim = repository.decide(claim_id, decision)
    if claim is not None:
        return claim
    if repository.get(claim_id) is None:
        raise HTTPException(404, "Ce dossier est introuvable.")
    raise HTTPException(409, "Une décision a déjà été enregistrée pour ce dossier.")


@router.get("/reviews/{claim_id}/attachments/{number}")
def download_attachment(
    claim_id: str, number: int, repository: PortalClaims = Depends(get_portal_claims),
) -> Response:
    attachment = repository.attachment(claim_id, number)
    if attachment is None:
        raise HTTPException(404, "Cette pièce jointe est introuvable.")
    name, content = attachment
    return Response(
        content=content, media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"},
    )
