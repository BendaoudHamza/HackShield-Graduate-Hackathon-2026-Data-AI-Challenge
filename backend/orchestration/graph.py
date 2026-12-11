"""Deterministic LangGraph workflow for the synthetic insurance domain.

The graph coordinates mandatory controls.  It never delegates control-flow
decisions to a language model and never gives the blind decision boundary raw
attachments.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import NotRequired, TypedDict
import re

from langgraph.graph import END, START, StateGraph

from backend.core.synthetic_pipeline import build_claim_from_agent_results
from backend.evidence.models import (
    AgentInput,
    AgentResult,
    CitationValidationResult,
    Decision,
    DecisionResult,
    DecisionRoute,
    EvidenceRelation,
    EvidenceStore,
    FraudSignal,
    SourceDescriptor,
    SourceType,
)
from backend.fraud.rules import signals_from_evidence_store
from backend.rag import ContractReasoner
from backend.rag.contract import parse_contract
from backend.evidence.validators import (
    validate_against_official_schema,
    validate_decision_citations,
)


class ClaimGraphState(TypedDict):
    claim: dict
    policy: dict
    agent_input: AgentInput
    specialist_agents: list[object]
    embedding_provider: NotRequired[object | None]
    agent_results: NotRequired[list[AgentResult]]
    rag_clause_ids: NotRequired[list[str]]
    rag_fallback: NotRequired[bool]
    evidence_store: NotRequired[EvidenceStore]
    decision: NotRequired[DecisionResult]
    relations: NotRequired[list[EvidenceRelation]]
    source_registry: NotRequired[dict[str, SourceDescriptor]]
    citation_validation: NotRequired[CitationValidationResult]
    fraud_signals: NotRequired[list[FraudSignal]]


def _trusted_source_registry(state: ClaimGraphState) -> dict[str, SourceDescriptor]:
    from backend.core.synthetic_pipeline import DATA
    from backend.rag.contract import parse_contract

    clauses = parse_contract(DATA / "contracts" / "auto-policy-synthetic.md")
    registry: dict[str, SourceDescriptor] = {
        "auto-policy": SourceDescriptor(
            source_id="auto-policy",
            source_type=SourceType.CONTRACT,
            source_ref_base="auto-policy-synthetic.md",
            allowed_locators=[f"C-{number:02d}" for number in range(1, 6)],
            trusted_content={item.clause_id: item.text for item in clauses},
        ),
    }
    discovered: dict[str, dict] = {}
    for result in state["agent_results"]:
        for evidence in result.evidences:
            if evidence.source_type is SourceType.CONTRACT or not evidence.source_ref:
                continue
            base, separator, locator = evidence.source_ref.partition("#")
            source_id = evidence.attributes.get("source_id")
            if not separator or not isinstance(source_id, str):
                continue
            entry = discovered.setdefault(
                source_id,
                {
                    "source_id": source_id,
                    "source_type": evidence.source_type,
                    "source_ref_base": base,
                    "sha256": evidence.attributes.get("source_sha256"),
                    "allowed_locators": [],
                },
            )
            if entry["source_type"] is evidence.source_type and entry["source_ref_base"] == base:
                entry["allowed_locators"].append(locator)
    registry.update(
        {
            source_id: SourceDescriptor(
                **{
                    **payload,
                    "allowed_locators": sorted(set(payload["allowed_locators"])),
                },
            )
            for source_id, payload in discovered.items()
        }
    )
    return registry


async def _specialists(state: ClaimGraphState) -> dict:
    results = await asyncio.gather(
        *(agent.analyze(state["agent_input"]) for agent in state["specialist_agents"])
    )
    return {"agent_results": list(results)}


async def _analyze(state: ClaimGraphState) -> dict:
    store, decision = build_claim_from_agent_results(
        state["claim"], state["policy"], state["agent_results"]
    )
    relations = [
        EvidenceRelation(
            relation_id=(
                f"rel-{re.sub(r'[^a-z0-9]+', '-', state['claim']['claim_id'].lower()).strip('-')}-"
                f"{assertion.assertion_id.removeprefix('assert-')}"
            ),
            source_id=assertion.evidence_ids[0],
            target_id=assertion.clause_ids[0],
            relation_type="supports",
            explanation=assertion.text,
        )
        for assertion in decision.assertions
        if assertion.evidence_ids and assertion.clause_ids
    ]
    evidence_by_id = {
        evidence.evidence_id: evidence for evidence in store.evidences
    }
    if "material_amount_mismatch" in decision.fraud_signals:
        declared = evidence_by_id.get("ev-form-declared-amount")
        documented = evidence_by_id.get("ev-pdf-estimate-amount")
        if declared is not None and documented is not None:
            declared_amount = float(declared.attributes["amount_eur"])
            documented_amount = float(documented.attributes["amount_eur"])
            difference = abs(declared_amount - documented_amount)
            ratio = difference / documented_amount if documented_amount > 0 else 1.0
            relations.append(
                EvidenceRelation(
                    relation_id=(
                        f"rel-{re.sub(r'[^a-z0-9]+', '-', state['claim']['claim_id'].lower()).strip('-')}-"
                        "declared-documented-amount"
                    ),
                    source_id=declared.evidence_id,
                    target_id=documented.evidence_id,
                    relation_type="contradicts",
                    explanation=(
                        "Le montant déclaré contredit matériellement le montant "
                        "documenté dans le devis."
                    ),
                    attributes={
                        "declared_amount_eur": declared_amount,
                        "documented_amount_eur": documented_amount,
                        "absolute_difference_eur": difference,
                        "relative_difference": ratio,
                    },
                )
            )
    return {
        "evidence_store": store,
        "decision": decision,
        "relations": relations,
        "source_registry": _trusted_source_registry(state),
        "fraud_signals": signals_from_evidence_store(store),
    }


async def _validate_evidence(state: ClaimGraphState) -> dict:
    validate_against_official_schema(state["evidence_store"])
    return {}


async def _contract_reasoning(state: ClaimGraphState) -> dict:
    """Verify cited clauses with hybrid retrieval when an embedding provider is enabled."""

    provider = state.get("embedding_provider")
    cited = [item for item in state["decision"].citations if re.fullmatch(r"C-\d{2}", item)]
    if provider is None or not cited:
        return {"rag_clause_ids": cited, "rag_fallback": provider is None}
    from backend.core.synthetic_pipeline import DATA

    clauses = parse_contract(DATA / "contracts" / "auto-policy-synthetic.md")
    by_id = {item.clause_id: item for item in clauses}
    reasoner = ContractReasoner(clauses, provider)
    verified: list[str] = []
    try:
        for clause_id in cited:
            clause = by_id[clause_id]
            matches = await reasoner.retrieve(f"{clause.title} {clause.text}", limit=3)
            if clause_id in {item.clause_id for item in matches}:
                verified.append(clause_id)
    except Exception:
        return {"rag_clause_ids": [], "rag_fallback": True}
    if set(verified) != set(cited):
        decision = state["decision"].model_copy(
            update={
                "decision": Decision.UNDETERMINED,
                "route": DecisionRoute.HUMAN_REVIEW,
                "eligible_amount_eur": None,
                "needs_human_review": True,
                "confidence": 0.0,
                "explanation": "Le RAG hybride n'a pas confirmé toutes les clauses citées.",
            }
        )
        return {"decision": decision, "rag_clause_ids": verified, "rag_fallback": False}
    return {"rag_clause_ids": verified, "rag_fallback": False}


async def _citation_firewall(state: ClaimGraphState) -> dict:
    validation = validate_decision_citations(
        state["decision"], state["evidence_store"], state["source_registry"]
    )
    if validation.valid:
        return {"citation_validation": validation}

    rejected = state["decision"].model_copy(
        update={
            "decision": Decision.UNDETERMINED,
            "route": DecisionRoute.HUMAN_REVIEW,
            "eligible_amount_eur": None,
            "needs_human_review": True,
            "confidence": 0.0,
            "explanation": "Le pare-feu de citations a rejeté la décision automatisée.",
        }
    )
    return {"decision": rejected, "citation_validation": validation}


def build_claim_graph():
    builder = StateGraph(ClaimGraphState)
    builder.add_node("specialists", _specialists)
    builder.add_node("analyze", _analyze)
    builder.add_node("contract_reasoner", _contract_reasoning)
    builder.add_node("validate_evidence", _validate_evidence)
    builder.add_node("citation_firewall", _citation_firewall)
    builder.add_edge(START, "specialists")
    builder.add_edge("specialists", "analyze")
    builder.add_edge("analyze", "contract_reasoner")
    builder.add_edge("contract_reasoner", "validate_evidence")
    builder.add_edge("validate_evidence", "citation_firewall")
    builder.add_edge("citation_firewall", END)
    return builder.compile(name="deepvision-claim-pipeline")


claim_graph = build_claim_graph()


async def execute_claim_graph(
    claim: dict,
    policy: dict,
    *,
    agent_input: AgentInput | None = None,
    specialist_agents: list[object] | None = None,
    embedding_provider: object | None = None,
) -> ClaimGraphState:
    if agent_input is None:
        from backend.multimodal.agents import AudioAgent, DocumentAgent, FormAgent, VisionAgent
        from backend.multimodal.pipeline import build_agent_input

        agent_input, routing_errors = build_agent_input(
            {**claim, "domain": claim.get("domain", "auto")},
            Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset" / "claims.json",
        )
        if routing_errors:
            raise ValueError("; ".join(str(item.get("message", "pièce invalide")) for item in routing_errors))
        specialist_agents = [
            FormAgent(form_ref_base="claims.json", form_source_id="claims"),
            DocumentAgent(),
            VisionAgent(),
            AudioAgent(),
        ]
    return await claim_graph.ainvoke(
        {
            "claim": claim,
            "policy": policy,
            "agent_input": agent_input,
            "specialist_agents": specialist_agents or [],
            "embedding_provider": embedding_provider,
        }
    )


__all__ = ["ClaimGraphState", "build_claim_graph", "claim_graph", "execute_claim_graph"]
