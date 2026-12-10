import json
from pathlib import Path

import pytest

from backend.orchestration.graph import execute_claim_graph


DATA = Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset"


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


@pytest.mark.asyncio
async def test_langgraph_has_explicit_deterministic_control_flow() -> None:
    graph = execute_claim_graph.__globals__["claim_graph"].get_graph()
    edges = {(edge.source, edge.target) for edge in graph.edges}

    assert ("__start__", "analyze") in edges
    assert ("analyze", "validate_evidence") in edges
    assert ("validate_evidence", "citation_firewall") in edges
    assert ("citation_firewall", "__end__") in edges
