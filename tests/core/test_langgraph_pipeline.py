import json
from pathlib import Path

import pytest

from backend.orchestration.graph import execute_claim_graph


DATA = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


class CountingEmbeddingProvider:
    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[1.0, float(index + 1)] for index, _ in enumerate(texts)]


@pytest.mark.asyncio
async def test_langgraph_runs_all_mandatory_controls_for_official_cases() -> None:
    claims = json.loads((DATA / "claims.json").read_text(encoding="utf-8"))
    policies = {
        item["policy_id"]: item
        for item in json.loads((DATA / "policies.json").read_text(encoding="utf-8"))
    }

    for claim in claims:
        state = await execute_claim_graph(claim, policies[claim["policy_id"]])
        assert state["evidence_store"].claim_id == claim["claim_id"]
        assert state["citation_validation"].valid is True
        assert state["citation_validation"].relevance_valid is True
        assert state["decision"].citations
        assert "audio" in {result.agent_name for result in state["agent_results"]}
        if claim["claim_id"] == "CLM-SYN-001":
            amount_assertion = next(
                item
                for item in state["decision"].assertions
                if item.assertion_id == "assert-indemnity-amount"
            )
            assert amount_assertion.evidence_ids == ["ev-pdf-estimate-amount"]
            assert amount_assertion.clause_ids == ["C-05"]
            assert "ev-pdf-estimate-amount" in state["decision"].citations
        if claim["claim_id"] == "CLM-SYN-003":
            contradiction = next(
                item
                for item in state["relations"]
                if item.relation_type.value == "contradicts"
            )
            assert contradiction.source_id == "ev-form-declared-amount"
            assert contradiction.target_id == "ev-pdf-estimate-amount"
            assert contradiction.attributes["declared_amount_eur"] == 9800
            assert contradiction.attributes["documented_amount_eur"] == 1850


@pytest.mark.asyncio
async def test_langgraph_has_explicit_deterministic_control_flow() -> None:
    graph = execute_claim_graph.__globals__["claim_graph"].get_graph()
    edges = {(edge.source, edge.target) for edge in graph.edges}

    assert ("__start__", "specialists") in edges
    assert ("specialists", "analyze") in edges
    assert ("analyze", "contract_reasoner") in edges
    assert ("contract_reasoner", "validate_evidence") in edges
    assert ("validate_evidence", "citation_firewall") in edges
    assert ("citation_firewall", "__end__") in edges


@pytest.mark.asyncio
async def test_hybrid_rag_is_used_when_embedding_provider_is_enabled() -> None:
    claim = json.loads((DATA / "claims.json").read_text(encoding="utf-8"))[0]
    policies = {
        item["policy_id"]: item
        for item in json.loads((DATA / "policies.json").read_text(encoding="utf-8"))
    }
    provider = CountingEmbeddingProvider()
    state = await execute_claim_graph(
        claim,
        policies[claim["policy_id"]],
        embedding_provider=provider,
    )

    assert provider.calls >= 1
    assert state["rag_fallback"] is False
    assert set(state["rag_clause_ids"]) == {"C-01", "C-05"}
