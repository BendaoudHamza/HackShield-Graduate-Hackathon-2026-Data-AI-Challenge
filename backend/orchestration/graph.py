"""Deterministic LangGraph workflow for the synthetic insurance domain.

The graph coordinates mandatory controls.  It never delegates control-flow
decisions to a language model and never gives the blind decision boundary raw
attachments.
"""

from __future__ import annotations

from typing import NotRequired, TypedDict
import re

from langgraph.graph import END, START, StateGraph

from backend.core.synthetic_pipeline import run_synthetic_claim
from backend.evidence.models import (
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
from backend.evidence.validators import (
    validate_against_official_schema,
    validate_decision_citations,
)


class ClaimGraphState(TypedDict):
    claim: dict
    policy: dict
    evidence_store: NotRequired[EvidenceStore]
    decision: NotRequired[DecisionResult]
    relations: NotRequired[list[EvidenceRelation]]
    source_registry: NotRequired[dict[str, SourceDescriptor]]
    citation_validation: NotRequired[CitationValidationResult]
    fraud_signals: NotRequired[list[FraudSignal]]


def _trusted_source_registry() -> dict[str, SourceDescriptor]:
    from backend.core.synthetic_pipeline import DATA
    from backend.rag.contract import parse_contract

    clauses = parse_contract(DATA / "contracts" / "auto-policy-synthetic.md")
    return {
        "claims": SourceDescriptor(
            source_id="claims",
            source_type=SourceType.FORM,
            source_ref_base="claims.json",
            allowed_locators=["/incident/date", "/estimated_amount_eur"],
        ),
        "estimate": SourceDescriptor(
            source_id="estimate",
            source_type=SourceType.PDF,
            source_ref_base="repair-estimate.txt",
            allowed_locators=["Montant total TTC", "Date du devis"],
        ),
        "auto-policy": SourceDescriptor(
            source_id="auto-policy",
            source_type=SourceType.CONTRACT,
            source_ref_base="auto-policy-synthetic.md",
            allowed_locators=[f"C-{number:02d}" for number in range(1, 6)],
            trusted_content={item.clause_id: item.text for item in clauses},
        ),
    }


async def _analyze(state: ClaimGraphState) -> dict:
    store, decision = run_synthetic_claim(state["claim"], state["policy"])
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
    return {
        "evidence_store": store,
        "decision": decision,
        "relations": relations,
        "source_registry": _trusted_source_registry(),
        "fraud_signals": signals_from_evidence_store(store),
    }


async def _validate_evidence(state: ClaimGraphState) -> dict:
    validate_against_official_schema(state["evidence_store"])
    return {}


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
            "explanation": "Citation Firewall rejected the automated decision.",
        }
    )
    return {"decision": rejected, "citation_validation": validation}


def build_claim_graph():
    builder = StateGraph(ClaimGraphState)
    builder.add_node("analyze", _analyze)
    builder.add_node("validate_evidence", _validate_evidence)
    builder.add_node("citation_firewall", _citation_firewall)
    builder.add_edge(START, "analyze")
    builder.add_edge("analyze", "validate_evidence")
    builder.add_edge("validate_evidence", "citation_firewall")
    builder.add_edge("citation_firewall", END)
    return builder.compile(name="deepvision-claim-pipeline")


claim_graph = build_claim_graph()


async def execute_claim_graph(claim: dict, policy: dict) -> ClaimGraphState:
    return await claim_graph.ainvoke({"claim": claim, "policy": policy})


__all__ = ["ClaimGraphState", "build_claim_graph", "claim_graph", "execute_claim_graph"]
