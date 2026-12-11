"""Couche service : gestion des dossiers, exécution du pipeline, audit."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.models_db import AuditEvent, Claim, Decision, Document, Evidence
from app.pipeline.context import DocumentInfo
from app.pipeline.errors import PipelineError
from app.pipeline.orchestrator import run_claim
from app.pipeline.agents.validation_agent import sniff_doc_type


def audit(
    db: Session,
    claim_pk: str | None,
    event: str,
    actor: str = "system",
    level: str = "info",
    **payload: Any,
) -> None:
    """Journalise un événement d'audit (jamais écrasé, horodaté)."""
    db.add(AuditEvent(
        claim_pk=claim_pk,
        actor=actor,
        event=event,
        level=level,
        payload=_clean_json(payload),
    ))


def _clean_json(obj: Any) -> Any:
    """Rend un objet sérialisable en JSON (datetime, Path, set...)."""
    if isinstance(obj, dict):
        return {str(k): _clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_clean_json(v) for v in obj]
    if isinstance(obj, (datetime,)):
        return obj.isoformat()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def save_upload(claim_id: str, doc_id: str, filename: str, content: bytes) -> Path:
    """Stocke une pièce sous uploads/<claim_id>/<doc_id>__<filename>."""
    safe_name = Path(filename).name
    folder = settings.upload_dir / claim_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{doc_id}__{safe_name}"
    path.write_bytes(content)
    return path


def create_claim(
    db: Session,
    claim_id: str,
    form: dict[str, Any],
    form_filename: str,
    form_path: Path,
    attachments: list[tuple[str, str, bytes]],  # (doc_id, filename, content)
) -> Claim:
    """Crée le dossier + ses documents (sans exécuter le pipeline)."""
    claim = Claim(claim_id=claim_id, status="received", form_json=form)
    db.add(claim)
    db.flush()

    db.add(Document(
        claim_pk=claim.id, doc_id="claim-form", filename=form_filename,
        doc_type="form", mime="application/json", size_bytes=form_path.stat().st_size,
        storage_path=str(form_path), status="ok",
    ))
    for doc_id, filename, content in attachments:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        doc_type = sniff_doc_type(filename, Path(filename)) or "other"
        path = save_upload(claim_id, doc_id, filename, content)
        db.add(Document(
            claim_pk=claim.id, doc_id=doc_id, filename=filename,
            doc_type=doc_type, mime="", size_bytes=len(content),
            storage_path=str(path),
            status="pending" if ext else "rejected",
        ))
    db.flush()
    audit(db, claim.id, "claim_created", claim_id=claim_id,
          n_documents=len(attachments) + 1)
    return claim


def build_document_infos(claim: Claim) -> list[DocumentInfo]:
    """Convertit les documents ORM en DocumentInfo pour le pipeline."""
    infos: list[DocumentInfo] = []
    for d in claim.documents:
        if d.doc_id == "claim-form":
            continue
        infos.append(DocumentInfo(
            doc_id=d.doc_id,
            filename=d.filename,
            path=Path(d.storage_path),
            doc_type=d.doc_type,
            mime=d.mime,
            size_bytes=d.size_bytes,
            status=d.status,
        ))
    return infos


def process_claim(db: Session, claim: Claim, actor: str = "system") -> dict[str, Any]:
    """Exécute le pipeline complet et persiste les résultats."""
    claim.status = "processing"
    db.flush()
    audit(db, claim.id, "processing_started", actor=actor)

    # Callback d'audit branché sur le contexte du pipeline
    def _audit(event: str, level: str = "info", **payload: Any) -> None:
        audit(db, claim.id, event, actor="pipeline", level=level, **payload)

    form = dict(claim.form_json or {})
    infos = build_document_infos(claim)

    try:
        result = run_claim(
            claim_id=claim.claim_id,
            form=form,
            form_source="claim.json",
            documents=infos,
            audit_fn=_audit,
        )
    except PipelineError as exc:
        claim.status = "failed"
        claim.error_state = exc.state.value
        audit(db, claim.id, "pipeline_failed", level="error",
              state=exc.state.value, message=exc.message)
        db.commit()
        raise
    except Exception as exc:  # panne imprévue : état observable
        claim.status = "failed"
        claim.error_state = "extraction_failed"
        audit(db, claim.id, "pipeline_crashed", level="error", error=str(exc))
        db.commit()
        raise

    # ---- persistance du résultat --------------------------------------
    decision_data = result["decision"]
    store = result["evidence_store"]

    # documents : statuts et analyses
    by_doc_id = {d.doc_id: d for d in claim.documents}
    for d in infos:
        orm_doc = by_doc_id.get(d.doc_id)
        if orm_doc:
            orm_doc.status = d.status
            orm_doc.analysis_json = _clean_json(d.analysis)
            orm_doc.ocr_text = d.ocr_text

    # preuves : remplacement propre
    claim.evidences.clear()
    for e in store["evidences"]:
        claim.evidences.append(Evidence(
            evidence_id=e["evidence_id"],
            source_type=e["source_type"],
            source_ref=e.get("source_ref", ""),
            claim_text=e["claim"],
            confidence=float(e["confidence"]),
            attributes=_clean_json(e.get("attributes", {})),
        ))

    # décisions : historisation (append)
    claim.decisions.append(Decision(
        decision=decision_data["decision"],
        route=decision_data["route"],
        justification=decision_data["justification"] or decision_data["explanation"],
        citations=decision_data["citations"],
        fraud_score_100=decision_data["fraud_score"],
        confidence=decision_data["confidence"],
        missing_info=decision_data["missing_info"],
        anomalies=decision_data["anomalies"],
        fraud_signals=decision_data["fraud_signals"],
        fraud_factors=decision_data["fraud_factors"],
        letter=decision_data["letter"],
        engine=decision_data["engine"],
    ))

    claim.status = "decided" if decision_data["decision"] != "HUMAN_REVIEW" else "needs_human_review"
    claim.decision = decision_data["decision"]
    claim.route = decision_data["route"]
    claim.fraud_score = decision_data["fraud_score"]
    claim.confidence = decision_data["confidence"]
    claim.processing_ms = int(result["total_ms"])
    audit(db, claim.id, "decision_produced",
          decision=decision_data["decision"], route=decision_data["route"],
          fraud_score=decision_data["fraud_score"],
          citations=decision_data["citations"])
    db.commit()
    return result


def load_demo_claim_payload(payload_dir: Path) -> tuple[dict[str, Any], list[tuple[str, str, bytes]]]:
    """Charge un dossier de démonstration depuis un répertoire du dépôt."""
    form = json.loads((payload_dir / "claim.json").read_text(encoding="utf-8"))
    attachments: list[tuple[str, str, bytes]] = []
    for idx, att in enumerate(form.get("attachments", []), start=1):
        p = payload_dir / att["path"]
        if p.exists():
            doc_id = f"attachment-{idx:02d}"
            attachments.append((doc_id, p.name, p.read_bytes()))
    return form, attachments


def apply_review(
    db: Session,
    claim: Claim,
    action: str,
    comment: str,
    reviewer: str,
) -> Claim:
    """Applique une décision de revue humaine (portail ajusteur)."""
    mapping = {
        "approve_covered": ("COVERED", "approved_by_human"),
        "reject_not_covered": ("NOT_COVERED", "rejected_by_human"),
        "request_info": (None, "info_requested"),
    }
    new_decision, audit_event = mapping[action]
    claim.review_decision = new_decision or "INFO_REQUESTED"
    claim.review_comment = comment
    claim.reviewed_by = reviewer
    claim.reviewed_at = datetime.now(timezone.utc)
    if new_decision:
        claim.decision = new_decision
        claim.status = "closed"
        claim.decisions.append(Decision(
            decision=new_decision,
            route="human_review",
            justification=f"Décision humaine ({reviewer}) : {comment}",
            citations=[],
            fraud_score_100=claim.fraud_score or 0.0,
            confidence=1.0,
            engine="human",
        ))
    else:
        claim.status = "needs_human_review"
    audit(db, claim.id, audit_event, actor=reviewer, comment=comment,
          new_decision=new_decision)
    db.commit()
    return claim
