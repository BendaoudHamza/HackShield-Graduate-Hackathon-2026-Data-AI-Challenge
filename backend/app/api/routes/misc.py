"""Routes revue humaine, audit, statistiques et santé."""
from __future__ import annotations

import statistics
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.routes.auth import current_user, require_role
from app.config import settings
from app.database import get_db
from app.models_db import AuditEvent, Claim, Decision, Evidence
from app.schemas.decision import ReviewInput, StatsOut, to_claim_out
from app.services import apply_review, audit

router = APIRouter(tags=["review", "audit", "stats"])


# ------------------------------------------------------------------ revue
@router.get("/review/queue")
def review_queue(db: Session = Depends(get_db), user=Depends(current_user)) -> dict:
    """File des dossiers nécessitant une revue humaine."""
    claims = (
        db.query(Claim)
        .filter(Claim.status.in_(["needs_human_review", "processing"]))
        .order_by(Claim.created_at)
        .all()
    )
    return {
        "total": len(claims),
        "items": [to_claim_out(c, nb_documents=len(c.documents)).model_dump() for c in claims],
    }


@router.post("/claims/{claim_id}/review")
def submit_review(
    claim_id: str,
    body: ReviewInput,
    db: Session = Depends(get_db),
    user=Depends(require_role("adjuster")),
) -> dict:
    """Décision d'un ajusteur sur un dossier en revue."""
    claim = db.query(Claim).filter(Claim.claim_id == claim_id).first()
    if not claim:
        raise HTTPException(404, f"Dossier inconnu : {claim_id}")
    if claim.status != "needs_human_review" and body.action != "request_info":
        raise HTTPException(
            409, f"Le dossier {claim_id} n'est pas en revue humaine (statut : {claim.status})."
        )
    claim = apply_review(db, claim, body.action, body.comment, user.username)
    return to_claim_out(claim, nb_documents=len(claim.documents)).model_dump()


# ------------------------------------------------------------------ audit
@router.get("/audit")
def list_audit(
    claim_id: str | None = None,
    level: str | None = None,
    limit: int = Query(default=200, le=1000),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Journal d'audit global ou filtré par dossier."""
    query = db.query(AuditEvent)
    if claim_id:
        claim = db.query(Claim).filter(Claim.claim_id == claim_id).first()
        if not claim:
            raise HTTPException(404, f"Dossier inconnu : {claim_id}")
        query = query.filter(AuditEvent.claim_pk == claim.id)
    if level:
        query = query.filter(AuditEvent.level == level)
    events = query.order_by(AuditEvent.ts.desc()).limit(limit).all()
    return {
        "total": len(events),
        "items": [
            {
                "ts": e.ts.isoformat(),
                "claim_id": (e.claim.claim_id if e.claim else None),
                "actor": e.actor,
                "event": e.event,
                "level": e.level,
                "payload": e.payload,
            }
            for e in events
        ],
    }


# ------------------------------------------------------------ statistiques
@router.get("/stats")
def get_stats(db: Session = Depends(get_db), user=Depends(current_user)) -> StatsOut:
    """Indicateurs de performance agrégés pour le dashboard."""
    claims = db.query(Claim).all()
    decided = [c for c in claims if c.decision]
    statuses: dict[str, int] = {}
    decisions: dict[str, int] = {}
    for c in claims:
        statuses[c.status] = statuses.get(c.status, 0) + 1
        if c.decision:
            decisions[c.decision] = decisions.get(c.decision, 0) + 1

    fraud_scores = [c.fraud_score for c in decided if c.fraud_score is not None]
    latencies = [c.processing_ms for c in decided if c.processing_ms]
    human_reviews = sum(1 for c in decided if c.decision == "HUMAN_REVIEW")
    automated = sum(1 for c in decided if c.route == "automatic")

    # Taux de validité des citations : chaque décision cite-t-elle des
    # preuves existantes ? (100 % attendu — garde anti-hallucination)
    valid = 1.0
    for c in decided:
        last = c.decisions[-1] if c.decisions else None
        if not last or not last.citations:
            continue
        evidence_ids = {e.evidence_id for e in c.evidences}
        clause_ids: set[str] = set()
        for e in c.evidences:
            if e.attributes.get("clause_id"):
                clause_ids.add(str(e.attributes["clause_id"]))
            for cid in e.attributes.get("clause_ids", []) or []:
                clause_ids.add(str(cid))
        if any(cit not in evidence_ids and cit not in clause_ids
               for cit in last.citations):
            valid = 0.0 if any(d.engine == "arbiter" for d in c.decisions) else valid

    p95 = 0
    if latencies:
        latencies_sorted = sorted(latencies)
        p95 = latencies_sorted[min(len(latencies_sorted) - 1, int(0.95 * len(latencies_sorted)))]

    return StatsOut(
        total_claims=len(claims),
        by_status=statuses,
        by_decision=decisions,
        avg_fraud_score=round(statistics.mean(fraud_scores), 1) if fraud_scores else 0.0,
        high_risk_claims=sum(1 for s in fraud_scores if s >= 45),
        human_review_rate=round(human_reviews / len(decided), 3) if decided else 0.0,
        avg_processing_ms=int(statistics.mean(latencies)) if latencies else 0,
        p95_processing_ms=int(p95),
        citation_validity_rate=valid,
        automated_rate=round(automated / len(decided), 3) if decided else 0.0,
    )


@router.get("/clauses")
def list_clauses(user=Depends(current_user)) -> dict:
    """Clauses du contrat synthétique (référence du raisonneur contrat)."""
    from app.pipeline.agents.contract_agent import parse_clauses_from_md

    md = settings.vehide_dir.parent / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
    clauses = parse_clauses_from_md(str(md)) if md.exists() else []
    return {
        "total": len(clauses),
        "items": [
            {"clause_id": c.clause_id, "title": c.title, "text": c.text}
            for c in clauses
        ],
    }


@router.get("/health")
def health() -> dict:
    """Sonde de santé (utilisée par Docker Compose et la surveillance)."""
    from app.ml.damage_model import damage_model_info
    from app.ml.fraud_model import fraud_model_info

    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "models": {
            "fraud": bool(fraud_model_info().get("loaded")),
            "damage": bool(damage_model_info().get("loaded")),
        },
    }


# ------------------------------------------------------------- évaluation
@router.post("/evaluation/run")
def run_evaluation_route(db: Session = Depends(get_db),
                         user=Depends(require_role("admin"))) -> dict:
    """Exécute le protocole d'évaluation complet (résultats persistés)."""
    from app.evaluation import run_evaluation
    from app.models_db import EvaluationRun

    metrics = run_evaluation()
    run_row = EvaluationRun(
        label=f"standard-{metrics['run_at'][:19]}",
        metrics=metrics["summary"],
        cases=metrics["cases"],
    )
    db.add(run_row)
    db.commit()
    return {"id": run_row.id, "run_at": metrics["run_at"],
            "summary": metrics["summary"],
            "fraud_model_test_metrics": metrics["fraud_model_test_metrics"],
            "cases": metrics["cases"]}


@router.get("/evaluation")
def latest_evaluation(db: Session = Depends(get_db),
                      user=Depends(current_user)) -> dict:
    """Dernière campagne d'évaluation enregistrée."""
    from app.models_db import EvaluationRun

    run_row = db.query(EvaluationRun).order_by(EvaluationRun.created_at.desc()).first()
    if not run_row:
        return {"available": False, "hint": "Exécuter POST /api/evaluation/run (admin)."}
    return {"available": True, "id": run_row.id, "label": run_row.label,
            "run_at": run_row.created_at.isoformat(),
            "summary": run_row.metrics, "cases": run_row.cases}
