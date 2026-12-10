"""Application service joining LangGraph, Citation Firewall and persistence."""

from __future__ import annotations

import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from backend.evidence.models import (
    AgentError,
    AgentEvent,
    AgentEventType,
    AgentMetrics,
    AgentResult,
    AgentStatus,
    DecisionRoute,
    PipelineErrorCode,
)
from backend.letter import build_letter
from backend.orchestration.graph import execute_claim_graph
from backend.services.persistence import PersistenceService


DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


def _policies() -> dict[str, dict]:
    payload = json.loads((DATA_ROOT / "policies.json").read_text(encoding="utf-8"))
    return {item["policy_id"]: item for item in payload}


class ClaimProcessingService:
    def __init__(self, persistence: PersistenceService):
        self.persistence = persistence

    async def process(self, claim_id: str) -> tuple[str, str]:
        document = await self.persistence.claims.get(claim_id)
        if document is None:
            raise LookupError("claim not found")

        claim = {**document.get("form_data", {}), "claim_id": claim_id, "domain": document.get("domain", "auto")}
        policy_id = claim.get("policy_id")
        policy = _policies().get(policy_id)
        if policy is None:
            raise ValueError("form_data.policy_id must reference a known synthetic policy")

        run_id = f"run-{uuid4().hex}"
        event_prefix = uuid4().hex
        await self.persistence.start_processing(claim_id, run_id, document["version"])
        await self.persistence.start_run(claim_id, run_id)
        await self.persistence.append_event(
            AgentEvent(
                event_id=f"evt-{event_prefix}-started",
                run_id=run_id,
                claim_id=claim_id,
                agent_name="coordinator",
                event_type=AgentEventType.STARTED,
            )
        )
        try:
            started = perf_counter()
            state = await execute_claim_graph(claim, policy)
            latency_ms = (perf_counter() - started) * 1000
            citation_valid = state["citation_validation"].valid
            agent_result = AgentResult(
                agent_name="deterministic_pipeline",
                claim_id=claim_id,
                status=AgentStatus.SUCCESS if citation_valid else AgentStatus.PARTIAL,
                evidences=state["evidence_store"].evidences,
                relations=state["relations"],
                errors=[] if citation_valid else [AgentError(code=PipelineErrorCode.CITATION_INVALID, message="Citation Firewall rejected the proposed decision.")],
                metrics=AgentMetrics(latency_ms=latency_ms, attempts=1, model="deterministic", prompt_tokens=0, completion_tokens=0, estimated_cost_usd=0),
            )
            await self.persistence.save_result(run_id, agent_result)
            public_fraud_score = state["decision"].fraud_score
            risk_level = "unknown" if public_fraud_score is None else ("high" if public_fraud_score >= 0.7 else ("medium" if public_fraud_score >= 0.3 else "low"))
            await self.persistence.save_fraud_assessment(
                claim_id,
                run_id,
                public_fraud_score,
                risk_level,
                state["fraud_signals"],
                "Insufficient evidence to estimate fraud risk." if risk_level == "unknown" else None,
            )
            if not state["citation_validation"].valid:
                await self.persistence.save_evidence_store(state["evidence_store"])
                await self.persistence.save_relations(claim_id, run_id, state["relations"])
                await self.persistence.append_decision(state["decision"], run_id)
                await self.persistence.save_letter(build_letter(state["decision"]), run_id)
                await self.persistence.ensure_pending_review(claim_id, "human_review", "Citation Firewall rejected the automated decision.")
                current = await self.persistence.claims.get(claim_id)
                await self.persistence.claims.update(
                    claim_id, {"status": "needs_human_review"}, current["version"]
                )
                await self.persistence.append_event(
                    AgentEvent(
                        event_id=f"evt-{event_prefix}-citation-invalid",
                        run_id=run_id,
                        claim_id=claim_id,
                        agent_name="citation-firewall",
                        event_type=AgentEventType.FAILED,
                        error_code=PipelineErrorCode.CITATION_INVALID,
                    )
                )
                await self.persistence.finish_run(run_id, "needs_human_review")
                return run_id, "needs_human_review"
            await self.persistence.save_evidence_store(state["evidence_store"])
            await self.persistence.save_relations(claim_id, run_id, state["relations"])
            await self.persistence.append_decision(state["decision"], run_id)
            await self.persistence.save_letter(build_letter(state["decision"]), run_id)
            current = await self.persistence.claims.get(claim_id)
            route = state["decision"].route
            final_status = {
                DecisionRoute.AUTOMATIC: "completed",
                DecisionRoute.HUMAN_REVIEW: "needs_human_review",
                DecisionRoute.FRAUD_REVIEW: "fraud_review",
            }[route]
            if route is not DecisionRoute.AUTOMATIC:
                await self.persistence.ensure_pending_review(claim_id, route.value, state["decision"].explanation)
            await self.persistence.claims.update(
                claim_id, {"status": final_status}, current["version"]
            )
            await self.persistence.append_event(
                AgentEvent(
                    event_id=f"evt-{event_prefix}-completed",
                    run_id=run_id,
                    claim_id=claim_id,
                    agent_name="coordinator",
                    event_type=AgentEventType.COMPLETED,
                    evidence_ids=[item.evidence_id for item in state["evidence_store"].evidences],
                )
            )
            await self.persistence.finish_run(run_id, final_status)
            return run_id, final_status
        except Exception:
            current = await self.persistence.claims.get(claim_id)
            await self.persistence.claims.update(
                claim_id, {"status": "failed"}, current["version"]
            )
            await self.persistence.append_event(
                AgentEvent(
                    event_id=f"evt-{event_prefix}-failed",
                    run_id=run_id,
                    claim_id=claim_id,
                    agent_name="coordinator",
                    event_type=AgentEventType.FAILED,
                    error_code=PipelineErrorCode.INTERNAL_ERROR,
                )
            )
            await self.persistence.finish_run(run_id, "failed")
            raise


__all__ = ["ClaimProcessingService"]
