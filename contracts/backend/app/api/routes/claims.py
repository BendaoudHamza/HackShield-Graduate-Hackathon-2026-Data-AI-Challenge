"""Routes de gestion des dossiers de sinistres.

- POST /claims            : création + upload pièces + exécution pipeline
- GET  /claims            : liste filtrée et paginée
- GET  /claims/{id}       : détail complet (preuves, décision, audit)
- POST /claims/{id}/process : re-traitement
- GET  /claims/{id}/documents/{doc_id}/file : pièce originale
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import (APIRouter, Depends, File, Form, HTTPException,
                     UploadFile)
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.routes.auth import current_user
from app.config import settings
from app.database import get_db
from app.models_db import Claim, Document
from app.schemas.decision import to_claim_out
from app.services import (audit, create_claim, load_demo_claim_payload,
                          process_claim)
from app.pipeline.errors import PipelineError

router = APIRouter(prefix="/claims", tags=["claims"])


def _get_claim(db: Session, claim_id: str) -> Claim:
    claim = db.query(Claim).filter(Claim.claim_id == claim_id).first()
    if not claim:
        raise HTTPException(404, f"Dossier inconnu : {claim_id}")
    return claim


def _read_form_file(file: UploadFile) -> dict:
    """Lit et valide le fichier de déclaration (JSON obligatoire)."""
    if not file.filename or not file.filename.lower().endswith(".json"):
        raise HTTPException(422, "La déclaration doit être un fichier JSON (claim.json).")
    content = file.file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Déclaration trop volumineuse (>{settings.max_upload_mb} Mo).")
    try:
        form = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(422, f"Déclaration JSON illisible : {exc}") from exc
    if not isinstance(form, dict):
        raise HTTPException(422, "La déclaration doit être un objet JSON.")
    if not form.get("claim_id"):
        raise HTTPException(422, "Champ obligatoire manquant : claim_id.")
    return form


@router.post("")
def create_new_claim(
    form_file: UploadFile = File(..., description="Déclaration JSON (claim.json)"),
    attachments: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Crée un dossier : déclaration JSON + pièces jointes, puis pipeline."""
    form = _read_form_file(form_file)
    claim_id = str(form["claim_id"])[:64]

    if db.query(Claim).filter(Claim.claim_id == claim_id).first():
        raise HTTPException(409, f"Un dossier existe déjà : {claim_id}")

    files: list[tuple[str, str, bytes]] = []
    for i, att in enumerate(attachments or [], start=1):
        content = att.file.read()
        if len(content) > settings.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"Pièce trop volumineuse : {att.filename}")
        ext = att.filename.rsplit(".", 1)[-1].lower() if "." in att.filename else ""
        allowed = {e.strip().lower() for e in settings.allowed_extensions.split(",")}
        if ext not in allowed:
            raise HTTPException(
                415, f"Format non supporté pour {att.filename} ('{ext}'). "
                     f"Autorisés : {', '.join(sorted(allowed))}."
            )
        files.append((f"attachment-{i:02d}", att.filename, content))

    # Déclaration persistée comme pièce du dossier
    form_dir = settings.upload_dir / claim_id
    form_dir.mkdir(parents=True, exist_ok=True)
    form_path = form_dir / "claim.json"
    form_path.write_bytes(json.dumps(form, ensure_ascii=False, indent=2).encode("utf-8"))

    claim = create_claim(db, claim_id, form, form_file.filename or "claim.json",
                         form_path, files)
    result = process_claim(db, claim, actor=user.username)
    return {
        "claim": to_claim_out(claim, nb_documents=len(claim.documents)).model_dump(),
        "result": result,
    }


@router.post("/demo")
def create_demo_claim(
    payload_dir: str = Form(default=str(settings.vehide_dir.parent / "sample-claim")),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Charge un dossier de démonstration officiel du dépôt."""
    path = Path(payload_dir)
    if not path.is_dir():
        raise HTTPException(404, f"Dossier de démo introuvable : {payload_dir}")
    form, attachments = load_demo_claim_payload(path)
    claim_id = str(form.get("claim_id", "CLM-DEMO"))
    if db.query(Claim).filter(Claim.claim_id == claim_id).first():
        existing = _get_claim(db, claim_id)
        result = process_claim(db, existing, actor=user.username)
        return {"claim": to_claim_out(existing, nb_documents=len(existing.documents)).model_dump(),
                "result": result}
    form_dir = settings.upload_dir / claim_id
    form_dir.mkdir(parents=True, exist_ok=True)
    form_path = form_dir / "claim.json"
    form_path.write_bytes(json.dumps(form, ensure_ascii=False, indent=2).encode("utf-8"))
    claim = create_claim(db, claim_id, form, "claim.json", form_path, attachments)
    result = process_claim(db, claim, actor=user.username)
    return {"claim": to_claim_out(claim, nb_documents=len(claim.documents)).model_dump(),
            "result": result}


@router.get("")
def list_claims(
    status_filter: str | None = None,
    decision: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Liste paginée des dossiers avec filtres."""
    query = db.query(Claim)
    if status_filter:
        query = query.filter(Claim.status == status_filter)
    if decision:
        query = query.filter(Claim.decision == decision)
    if q:
        query = query.filter(Claim.claim_id.ilike(f"%{q}%"))
    total = query.count()
    claims = (
        query.order_by(Claim.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [to_claim_out(c, nb_documents=len(c.documents)).model_dump() for c in claims],
    }


@router.get("/{claim_id}")
def get_claim(claim_id: str, db: Session = Depends(get_db),
              user=Depends(current_user)) -> dict:
    """Détail complet : déclaration, documents, preuves, décision, audit."""
    claim = _get_claim(db, claim_id)
    last_decision = (
        claim.decisions[-1] if claim.decisions else None
    )
    return {
        "claim": to_claim_out(claim, nb_documents=len(claim.documents)).model_dump(),
        "form": claim.form_json,
        "documents": [
            {
                "doc_id": d.doc_id,
                "filename": d.filename,
                "doc_type": d.doc_type,
                "status": d.status,
                "size_bytes": d.size_bytes,
                "analysis": d.analysis_json,
                "ocr_text": (d.ocr_text or "")[:4000] or None,
            }
            for d in claim.documents
        ],
        "evidences": [
            {
                "evidence_id": e.evidence_id,
                "source_type": e.source_type,
                "source_ref": e.source_ref,
                "claim": e.claim_text,
                "confidence": e.confidence,
                "attributes": e.attributes,
            }
            for e in claim.evidences
        ],
        "decision": (
            {
                "decision": last_decision.decision,
                "route": last_decision.route,
                "justification": last_decision.justification,
                "citations": last_decision.citations,
                "fraud_score_100": last_decision.fraud_score_100,
                "confidence": last_decision.confidence,
                "missing_info": last_decision.missing_info,
                "anomalies": last_decision.anomalies,
                "fraud_signals": last_decision.fraud_signals,
                "fraud_factors": last_decision.fraud_factors,
                "letter": last_decision.letter,
                "engine": last_decision.engine,
                "created_at": last_decision.created_at.isoformat(),
            }
            if last_decision else None
        ),
        "review": {
            "decision": claim.review_decision,
            "comment": claim.review_comment,
            "reviewed_by": claim.reviewed_by,
            "reviewed_at": claim.reviewed_at.isoformat() if claim.reviewed_at else None,
        },
        "audit": [
            {
                "ts": a.ts.isoformat(),
                "actor": a.actor,
                "event": a.event,
                "level": a.level,
                "payload": a.payload,
            }
            for a in sorted(claim.audit_events, key=lambda x: x.ts)
        ],
    }


@router.post("/{claim_id}/process")
def reprocess_claim(claim_id: str, db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    """Re-exécute le pipeline (ex. après correction de pièces)."""
    claim = _get_claim(db, claim_id)
    result = process_claim(db, claim, actor=user.username)
    return {"claim": to_claim_out(claim, nb_documents=len(claim.documents)).model_dump(),
            "result": result}


@router.get("/{claim_id}/documents/{doc_id}/file")
def download_document(claim_id: str, doc_id: str, db: Session = Depends(get_db),
                      user=Depends(current_user)) -> FileResponse:
    """Sert la pièce originale (authentifié)."""
    claim = _get_claim(db, claim_id)
    doc = next((d for d in claim.documents if d.doc_id == doc_id), None)
    if not doc:
        raise HTTPException(404, f"Pièce inconnue : {doc_id}")
    path = Path(doc.storage_path)
    if not path.exists():
        raise HTTPException(410, "Fichier introuvable sur le stockage")
    return FileResponse(path, filename=doc.filename)
