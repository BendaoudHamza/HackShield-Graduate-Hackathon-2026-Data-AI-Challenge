import os
from datetime import datetime, timedelta, timezone
from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import ContractChunk, FraudAssessment, Snapshot, session
from ..intake import read_snapshot
from ..models import EvidenceStore, Identifier, Model, Score
from ..policy.api import policy_for
from ..policy.coverage import AUTO_RULE_DIGEST
from . import semantic
from .graph import InvestigationGraph, investigation_graph
from .history import history
from .rules import Indicator, Settings, digest, score, structured
from .similarity import narrative_links

router = APIRouter(prefix="/api/v1/claims", tags=["investigation"])
Database = Annotated[Session, Depends(session)]


class RiskReport(Model):
    claim_id: Identifier
    score: Score | None
    band: Literal["unassessed", "low", "elevated", "high"]
    assessment_status: Literal["assessed", "partial", "unassessed"]
    signals: list[str]
    signal_details: list[Indicator]
    rule_version: str
    config_digest: str
    thresholds: dict[str, float]
    comparison_counts: dict[str, int]
    semantic_status: str
    historical_similarity_status: str
    embedding_calls: int
    generation_calls: int
    duration_ms: float


def analyze(db, claim_id):
    start = perf_counter()
    store = read_snapshot(claim_id, db)
    cfg = Settings.configured()
    links, historical, historical_checks = history(db, store, cfg)
    # Serialize cold requests for the same immutable snapshot (including model invocation).
    order = db.scalar(
        select(Snapshot.publication_order).where(Snapshot.claim_id == claim_id).with_for_update()
    )
    similar, embeddings, similarity_status = narrative_links(db, store, order, cfg.narrative_similarity)
    links.extend(similar)
    config_id = digest(cfg.model_dump(mode="json"))
    policy = policy_for(db, store)
    clause = db.get(ContractChunk, (policy.contract_version, "C-04")) if policy else None
    # Only the reviewed contract's C-04 is known to be a review provision.
    if policy and policy.rule_digest != AUTO_RULE_DIGEST:
        clause = None
    signature = digest(
        "investigation-v1",
        digest(store.model_dump_json()),
        similarity_status,
        os.getenv("GEMINI_EMBEDDING_MODEL"),
        config_id,
        sorted(l.model_dump_json() for l in links),
        [h.model_dump_json() for h in historical],
        os.getenv("GEMINI_MODEL"),
        os.getenv("GEMINI_FALLBACK_MODEL"),
        bool(os.getenv("GEMINI_API_KEY")),
        clause.contract_version if clause else None,
    )
    now = datetime.now(timezone.utc)
    record = db.get(FraudAssessment, claim_id)
    if record and record.signature == signature:
        retryable = record.report["semantic_status"] in {"provider_error", "invalid_output"}
        if not retryable or now - record.assessed_at < timedelta(minutes=2):
            db.info["fraud_cache_hit"]=True
            db.commit()
            return record
    checks, findings = structured(store, cfg)
    interpreted, extra, status, calls = semantic.compare(store)
    findings.extend(extra)
    findings.extend(historical)
    related = {l.claim_id for l in links}
    prior = (
        {
            s.claim_id: EvidenceStore.model_validate(s.payload)
            for s in db.scalars(select(Snapshot).where(Snapshot.claim_id.in_(related)))
        }
        if related
        else {}
    )
    for signal in findings:
        store.resolve(signal.evidence_ids)
        for ref in signal.historical_evidence:
            prior[ref.claim_id].resolve([ref.evidence_id])
    risk, band, details = score(findings, checks + interpreted + historical_checks, cfg)
    assessment_status = (
        "unassessed" if risk is None else "assessed" if status in {"complete", "not_needed"} else "partial"
    )
    report = RiskReport(
        claim_id=claim_id,
        score=risk,
        band=band,
        assessment_status=assessment_status,
        signals=[f.signal_id for f in details],
        signal_details=details,
        rule_version=cfg.version,
        config_digest=config_id,
        thresholds={"elevated": cfg.elevated, "high": cfg.high},
        comparison_counts={
            "structured": checks,
            "semantic": interpreted,
            "historical_keys": historical_checks,
        },
        historical_similarity_status=similarity_status,
        embedding_calls=embeddings,
        semantic_status=status,
        generation_calls=calls,
        duration_ms=(perf_counter() - start) * 1000,
    )
    graph = investigation_graph(store, details, links, prior, clause)
    if record is None:
        record = FraudAssessment(claim_id=claim_id)
        db.add(record)
    record.signature = signature
    record.assessed_at = now
    record.report = report.model_dump(mode="json")
    record.graph = graph
    db.commit()
    return record


@router.get("/{claim_id}/fraud", response_model=RiskReport)
def fraud(claim_id: Identifier, db: Database):
    return analyze(db, claim_id).report


@router.get("/{claim_id}/graph", response_model=InvestigationGraph)
def graph(claim_id: Identifier, db: Database):
    return analyze(db, claim_id).graph
