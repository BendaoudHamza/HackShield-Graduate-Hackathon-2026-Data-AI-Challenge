"""Application service joining LangGraph, Citation Firewall and persistence."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from backend.evidence.models import (
    AgentEvent,
    AgentEventType,
    AgentStatus,
    DecisionRoute,
    PipelineErrorCode,
)
from backend.letter import build_letter
from backend.multimodal.agents import AudioAgent, DocumentAgent, FormAgent, VisionAgent
from backend.orchestration.graph import execute_claim_graph
from backend.providers.openai import OpenAIProvider, OpenAISettings
from backend.services.attachments import (
    AttachmentIntegrityError,
    build_persisted_agent_input,
    build_synthetic_agent_input,
)
from backend.services.persistence import PersistenceService


DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


def _policies() -> dict[str, dict]:
    payload = json.loads((DATA_ROOT / "policies.json").read_text(encoding="utf-8"))
    return {item["policy_id"]: item for item in payload}


class ClaimProcessingService:
    def __init__(self, persistence: PersistenceService, upload_root: Path | None = None):
        self.persistence = persistence
        self.upload_root = (upload_root or Path("var/uploads")).resolve()

    async def process(self, claim_id: str) -> tuple[str, str]:
        document = await self.persistence.claims.get(claim_id)
        if document is None:
            raise LookupError("Dossier introuvable.")

        claim = {**document.get("form_data", {}), "claim_id": claim_id, "domain": document.get("domain", "auto")}
        policy_id = claim.get("policy_id")
        policy = _policies().get(policy_id)
        if policy is None:
            raise ValueError("form_data.policy_id doit référencer une police connue.")

        run_id = f"run-{uuid4().hex}"
        event_prefix = uuid4().hex
        await self.persistence.start_processing(claim_id, run_id, document["version"])
        persisted_attachments = await self.persistence.list_attachments(claim_id)
        mode = "real" if persisted_attachments or not claim.get("attachments") else "synthetic"
        await self.persistence.start_run(claim_id, run_id, mode)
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
            if mode == "synthetic":
                agent_input = build_synthetic_agent_input(
                    document.get("form_data", {}),
                    claim_id=claim_id,
                    domain=document.get("domain", "auto"),
                    run_id=run_id,
                )
                agents = [
                    FormAgent(form_ref_base="claims.json", form_source_id="claims"),
                    DocumentAgent(),
                    VisionAgent(),
                    AudioAgent(),
                ]
            else:
                agent_input = await build_persisted_agent_input(
                    self.persistence,
                    claim_id=claim_id,
                    domain=document.get("domain", "auto"),
                    form_data=document.get("form_data", {}),
                    run_id=run_id,
                    storage_root=self.upload_root,
                )
                claim = {
                    **agent_input.form_data,
                    "claim_id": claim_id,
                    "domain": document.get("domain", "auto"),
                }
                agents = [
                    FormAgent(form_ref_base="form_data", form_source_id=f"form-{claim_id}"),
                    DocumentAgent(),
                    VisionAgent(),
                    AudioAgent(),
                ]

            for agent in agents:
                for event_type in (AgentEventType.PENDING, AgentEventType.STARTED):
                    await self.persistence.append_event(
                        AgentEvent(
                            event_id=f"evt-{event_prefix}-{agent.name}-{event_type.value}",
                            run_id=run_id,
                            claim_id=claim_id,
                            agent_name=agent.name,
                            event_type=event_type,
                        )
                    )

            openai_provider = None
            openai_settings = OpenAISettings()
            ai_requested = openai_settings.ai_enabled
            try:
                if ai_requested and openai_settings.api_key is not None:
                    openai_provider = OpenAIProvider(openai_settings)
                state = await execute_claim_graph(
                    claim,
                    policy,
                    agent_input=agent_input,
                    specialist_agents=agents,
                    embedding_provider=openai_provider,
                )
                if openai_provider is not None:
                    usage = await openai_provider.cost_tracker.snapshot()
                    await self.persistence.update_run_usage(
                        run_id, estimated_cost_usd=float(usage["total_usd"])
                    )
            finally:
                if openai_provider is not None:
                    await openai_provider.close()
            citation_valid = state["citation_validation"].valid
            fallback_used = False
            for result in state["agent_results"]:
                await self.persistence.save_result(run_id, result)
                fallback_used = fallback_used or any(
                    error.code in {
                        PipelineErrorCode.PROVIDER_UNAVAILABLE,
                        PipelineErrorCode.TIMEOUT,
                    }
                    for error in result.errors
                )
                event_type = {
                    AgentStatus.SUCCESS: AgentEventType.COMPLETED,
                    AgentStatus.PARTIAL: AgentEventType.COMPLETED,
                    AgentStatus.FAILURE: AgentEventType.FAILED,
                    AgentStatus.SKIPPED: AgentEventType.SKIPPED,
                }[result.status]
                await self.persistence.append_event(
                    AgentEvent(
                        event_id=f"evt-{event_prefix}-{result.agent_name}-{event_type.value}",
                        run_id=run_id,
                        claim_id=claim_id,
                        agent_name=result.agent_name,
                        event_type=event_type,
                        latency_ms=result.metrics.latency_ms,
                        error_code=(result.errors[0].code if event_type is AgentEventType.FAILED else None),
                        evidence_ids=[item.evidence_id for item in result.evidences],
                    )
                )
            fallback_used = fallback_used or (ai_requested and state.get("rag_fallback", False))
            if fallback_used:
                mode = "fallback"
                await self.persistence.update_run_mode(run_id, mode)

            public_fraud_score = state["decision"].fraud_score
            risk_level = "unknown" if public_fraud_score is None else ("high" if public_fraud_score >= 0.7 else ("medium" if public_fraud_score >= 0.3 else "low"))
            await self.persistence.save_fraud_assessment(
                claim_id,
                run_id,
                public_fraud_score,
                risk_level,
                state["fraud_signals"],
                "Les preuves sont insuffisantes pour évaluer le risque de fraude." if risk_level == "unknown" else None,
            )
            if not state["citation_validation"].valid:
                await self.persistence.save_evidence_store(state["evidence_store"])
                await self.persistence.save_relations(claim_id, run_id, state["relations"])
                await self.persistence.append_decision(state["decision"], run_id)
                await self.persistence.save_letter(build_letter(state["decision"]), run_id)
                await self.persistence.ensure_pending_review(claim_id, "human_review", "Le pare-feu de citations a rejeté la décision automatisée.")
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
        except Exception as exc:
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
                    error_code=(
                        PipelineErrorCode.INVALID_INPUT
                        if isinstance(exc, AttachmentIntegrityError)
                        else PipelineErrorCode.INTERNAL_ERROR
                    ),
                )
            )
            await self.persistence.finish_run(run_id, "failed")
            raise


__all__ = ["ClaimProcessingService"]
