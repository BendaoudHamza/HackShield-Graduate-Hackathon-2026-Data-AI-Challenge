"""Claim-scoped operational metrics. Aggregate durable events without reading attachments."""

from collections import Counter, defaultdict
from decimal import Decimal
from math import ceil
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from pydantic import BaseModel

from .db import (
    DecisionVersion,
    ProcessingJob,
    ModelInvocation,
    InvestigationEvent,
    session,
)
from .investigation.access import identity, authorize
from .models import Identifier

router = APIRouter(tags=["operations"])
Database = Annotated[Session, Depends(session)]


class AgentStats(BaseModel):
    checkpoint_hits: int = 0
    calls: int = 0
    success: int = 0
    partial: int = 0
    failed: int = 0
    skipped: int = 0
    retries: int = 0
    total_ms: float = 0
    success_rate: float | None = None
    failure_rate: float | None = None


class Usage(BaseModel):
    duration_ms: float = 0
    calls_reporting_input_tokens: int = 0
    calls_reporting_output_tokens: int = 0
    invocations: int = 0
    retries: int = 0
    failures: int = 0
    circuit_open: int = 0
    unfinished: int = 0
    input_tokens_reported: int = 0
    output_tokens_reported: int = 0
    estimated_known_usd: Decimal = Decimal(0)
    unpriced_calls: int = 0


class Analytics(BaseModel):
    processed_claims: int
    decision_distribution: dict[str, int]
    route_rates: dict[str, float | None]
    fraud_risk_distribution: dict[str, int]
    daily_first_completions: dict[str, int]
    completed_runs: int
    failed_runs: int
    average_processing_ms: float | None
    p95_processing_ms: float | None
    agent_stats: dict[str, AgentStats]
    review_workload: dict[str, int]
    model_usage: dict[str, dict[str, dict[str, Usage]]]
    estimated_processing_usd: Decimal | None
    processing_unpriced_calls: int
    fallback_events: dict[str, int]
    fraud_cache_hits: int


@router.get("/ready")
def ready(db: Database):
    try:
        ok = db.scalar(
            text(
                "SELECT version_num='0008' AND EXISTS(SELECT 1 FROM pg_extension WHERE extname='vector') FROM alembic_version"
            )
        )
    except Exception:
        ok = False
    if not ok:
        raise HTTPException(503, "storage_not_ready")
    return {"status": "ready"}


@router.get("/api/v1/analytics", response_model=Analytics)
def analytics(
    user: Annotated[tuple, Depends(identity)],
    db: Database,
    claim_id: Identifier | None = None,
):
    grants = user[1].claims
    if claim_id:
        authorize(user, claim_id)

    def scoped(query, column):
        if claim_id:
            return query.where(column == claim_id)
        return query if "*" in grants else query.where(column.in_(grants))

    versions = db.execute(
        scoped(
            select(
                DecisionVersion.claim_id,
                DecisionVersion.action,
                DecisionVersion.detail,
                DecisionVersion.created_at,
                DecisionVersion.version,
            ).order_by(DecisionVersion.version),
            DecisionVersion.claim_id,
        )
    )
    latest, actions, first = {}, {}, {}
    for cid, action, detail, at, _ in versions:
        if action == "automated":
            latest[cid] = detail["decision"]
            first.setdefault(cid, at.date().isoformat())
        actions[cid] = action
    count = len(latest)
    decisions = Counter(d["decision"] for d in latest.values())
    routes = Counter(d["route"] for d in latest.values())
    risk = Counter()
    workload = Counter()
    for cid, d in latest.items():
        if actions[cid] in ("approve", "decline"):
            continue
        if actions[cid] != "automated" or d["needs_human_review"]:
            workload[
                "high"
                if actions[cid] == "escalate" or d["route"] == "fraud_review"
                else "normal"
            ] += 1
    bands = scoped(
        select(
            DecisionVersion.claim_id, DecisionVersion.evidence["risk_band"].as_string()
        )
        .where(DecisionVersion.action == "automated")
        .distinct(DecisionVersion.claim_id)
        .order_by(DecisionVersion.claim_id, DecisionVersion.version.desc()),
        DecisionVersion.claim_id,
    )
    for _, band in db.execute(bands):
        risk[band or "unassessed"] += 1
    times = []
    agents = defaultdict(AgentStats)
    fallbacks = Counter()
    cache = failed = 0
    legacy = False
    uncertain_agent = False
    expected = Counter()
    observed = Counter()
    for job_id, events in db.execute(
        scoped(
            select(ProcessingJob.job_id, ProcessingJob.events), ProcessingJob.claim_id
        )
    ):
        for e in events:
            if e["stage"] == "completed":
                times.append(e["duration_ms"])
                legacy |= not bool(e.get("trace_id"))
            elif e["stage"] == "error":
                failed += 1
            elif e["stage"] == "evidence_validated":
                for modality, hits in e.get("checkpoint_hits", {}).items():
                    agents[modality].checkpoint_hits += hits
            elif e["stage"] == "extraction":
                a = e["agent"]
                stats = agents[a["source_type"]]
                stats.calls += 1
                setattr(stats, a["status"], getattr(stats, a["status"]) + 1)
                stats.retries += a["attempts"] - 1
                stats.total_ms += a["duration_ms"]
                uncertain_agent |= "timeout" in a["errors"]
            elif e["stage"] == "policy_assessed":
                expected[job_id, "policy"] += e.get("embedding_calls", 0)
                if e.get("mode") == "keyword":
                    fallbacks["keyword_policy"] += 1
            elif e["stage"] == "risk_assessed":
                if not e.get("cache_hit"):
                    expected[job_id, "fraud"] += e.get("embedding_calls", 0) + e.get(
                        "generation_calls", 0
                    )
                cache += int(e.get("cache_hit", False))
                if e.get("semantic_status") in (
                    "provider_error",
                    "unavailable",
                    "invalid_output",
                ):
                    fallbacks["semantic_incomplete"] += 1
    for stats in agents.values():
        if not stats.calls:
            continue
        stats.success_rate = stats.success / stats.calls
        stats.failure_rate = stats.failed / stats.calls
    for kind, detail in db.execute(
        scoped(
            select(InvestigationEvent.kind, InvestigationEvent.detail).where(
                InvestigationEvent.kind.in_(["chat", "letter_rendered"])
            ),
            InvestigationEvent.claim_id,
        )
    ):
        mode = (detail.get("response", {}) if kind == "chat" else detail).get("mode")
        if mode in ("offline", "provider_fallback", "template", "template_fallback"):
            fallbacks[kind + "_" + mode] += 1
    usage = {}
    cost = Decimal(0)
    unknown = 0
    for row in db.scalars(scoped(select(ModelInvocation), ModelInvocation.claim_id)):
        u = (
            usage.setdefault(row.agent, {})
            .setdefault(row.model, {})
            .setdefault(row.operation, Usage())
        )
        if row.operation != "discovery" and row.attempt <= 1:
            observed[row.job_id, row.agent] += 1
        if row.status == "circuit_open":
            u.circuit_open += 1
            continue
        u.duration_ms += row.duration_ms or 0
        u.calls_reporting_input_tokens += int(row.input_tokens is not None)
        u.calls_reporting_output_tokens += int(row.output_tokens is not None)
        u.invocations += 1
        u.retries += int(row.attempt > 1)
        u.failures += int(row.status not in ("started", "success"))
        u.unfinished += int(row.status == "started")
        u.input_tokens_reported += row.input_tokens or 0
        u.output_tokens_reported += row.output_tokens or 0
        if row.operation == "discovery":
            continue
        if row.cost_usd is None:
            u.unpriced_calls += 1
            unknown += int(row.job_id is not None)
        else:
            u.estimated_known_usd += row.cost_usd
            if row.job_id:
                cost += row.cost_usd
    return Analytics(
        processed_claims=count,
        decision_distribution=decisions,
        route_rates={
            k: routes[k] / count if count else None
            for k in ("automatic", "human_review", "fraud_review")
        },
        fraud_risk_distribution=risk,
        daily_first_completions=Counter(first.values()),
        completed_runs=len(times),
        failed_runs=failed,
        average_processing_ms=sum(times) / len(times) if times else None,
        p95_processing_ms=sorted(times)[ceil(0.95 * len(times)) - 1] if times else None,
        agent_stats=agents,
        review_workload=workload,
        model_usage=usage,
        estimated_processing_usd=None
        if legacy or uncertain_agent or unknown or (expected - observed) or not times
        else cost,
        processing_unpriced_calls=unknown,
        fallback_events=fallbacks,
        fraud_cache_hits=cache,
    )
