"""End-to-end tests for the VeriClaim pipeline, contract RAG, consistency, and perturbations."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from backend.agents.contract_rag import parse_contract_clauses, retrieve_clauses
from backend.agents.form_agent import analyze_form
from backend.orchestrator import process_claim
from backend.reasoning.citation_validator import validate_citations
from backend.reasoning.consistency_and_fraud import evaluate_consistency_and_fraud
from backend.reasoning.llm_client import OllamaClient
from backend.schemas import EvidenceItem, validate_against_contract

REPO_ROOT = Path(__file__).resolve().parent.parent


def _offline_http() -> httpx.AsyncClient:
    def _fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Offline test", request=request)

    return httpx.AsyncClient(transport=httpx.MockTransport(_fail))


def _offline_llm() -> OllamaClient:
    return OllamaClient(
        base_url="http://127.0.0.1:59999",
        client=_offline_http(),
    )


@pytest.mark.asyncio
async def test_e2e_synthetic_dataset_matches_expected_outcomes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")

    claims_path = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
    expected_path = REPO_ROOT / "data" / "synthetic-dataset" / "expected-results.json"
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    expected_by_id = {
        row["claim_id"]: row
        for row in json.loads(expected_path.read_text(encoding="utf-8"))
    }

    decision_map = {
        "CLM-SYN-001": "covered",
        "CLM-SYN-002": "human_review",
        "CLM-SYN-003": "fraud_review",
        "CLM-SYN-004": "not_covered",
    }

    base_dir = claims_path.parent
    llm = _offline_llm()
    embed = _offline_http()

    for claim in claims:
        claim_id = claim["claim_id"]
        expected = expected_by_id[claim_id]

        store, result = await process_claim(
            claim, base_dir=base_dir, llm_client=llm, embed_client=embed
        )

        assert store is not None
        validate_against_contract(store)
        assert validate_citations(result.cited_evidence_ids, store) == (True, [])
        assert result.decision == decision_map[claim_id]
        assert result.latency_ms is not None and result.latency_ms >= 0

        for req_clause in expected["required_citations"]:
            expected_ev_id = f"ev-contract-{req_clause.lower().replace('-', '')}"
            assert expected_ev_id in result.cited_evidence_ids

        if claim_id == "CLM-SYN-001":
            assert result.error_state is None
            assert store.fraud.score < 0.3
            assert store.consistency.status == "consistent"
        elif claim_id == "CLM-SYN-002":
            assert result.error_state == "needs_human_review"
            assert store.consistency.status == "ambiguous"
        elif claim_id == "CLM-SYN-003":
            assert result.error_state == "needs_human_review"
            assert store.fraud.score >= 0.6
            assert len(store.fraud.signals) >= 2
            assert store.consistency.status == "inconsistent"
        elif claim_id == "CLM-SYN-004":
            assert result.error_state is None
            assert store.fraud.score < 0.3


@pytest.mark.asyncio
async def test_e2e_sample_demo_claim_succeeds_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    demo_path = REPO_ROOT / "data" / "sample-claim" / "claim.json"
    claim = json.loads(demo_path.read_text(encoding="utf-8"))

    store, result = await process_claim(
        claim,
        base_dir=demo_path.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
    )
    assert store is not None
    validate_against_contract(store)
    assert result.decision == "covered"
    assert result.error_state is None
    assert validate_citations(result.cited_evidence_ids, store) == (True, [])
    assert "CLM-DEMO-001" in result.draft_letter


@pytest.mark.asyncio
async def test_malformed_and_empty_claims_return_invalid_input() -> None:
    for bad_claim in [
        {},
        {"claim_id": "CLM-BAD-1"},
        {"claim_id": "CLM-BAD-2", "incident": {"date": "not-a-date", "type": "collision"}, "estimated_amount_eur": 500},
        {"claim_id": "CLM-BAD-3", "incident": {"date": "2026-11-17", "type": "collision"}, "estimated_amount_eur": -100},
    ]:
        store, result = await process_claim(bad_claim, llm_client=_offline_llm())
        assert store is None
        assert result.decision == "human_review"
        assert result.error_state == "invalid_input"


@pytest.mark.asyncio
async def test_form_agent_normalizes_french_fields() -> None:
    french_claim = {
        "numero_dossier": "CLM-FR-001",
        "numero_police": "POL-FR-99",
        "date_sinistre": "2026-11-19",
        "type_sinistre": "Panne mécanique",
        "circonstances": "Panne moteur sans collision sur autoroute.",
        "montant_estime": 2400,
        "pieces_jointes": ["devis-garage.pdf"],
    }
    items, err = await analyze_form(french_claim)
    assert err is None
    assert len(items) == 1
    attrs = items[0].attributes
    assert attrs["damage_type"] == "mechanical_failure"
    assert attrs["declared_amount"] == 2400.0
    assert attrs["incident_date"] == "2026-11-19"
    assert attrs["policy_id"] == "POL-FR-99"
    assert attrs["has_repair_estimate"] is True


@pytest.mark.asyncio
async def test_contract_rag_hybrid_and_bm25_fallback() -> None:
    contract_path = (
        REPO_ROOT
        / "data"
        / "synthetic-dataset"
        / "contracts"
        / "auto-policy-synthetic.md"
    )
    clauses = parse_contract_clauses(contract_path)
    assert len(clauses) == 5

    # Offline -> BM25 fallback
    def _fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Offline", request=request)

    offline_http = httpx.AsyncClient(transport=httpx.MockTransport(_fail))
    fallback_items = await retrieve_clauses(
        "CLM-SYN-004",
        "mechanical failure without collision excluded",
        top_k=2,
        client=offline_http,
    )
    assert len(fallback_items) == 2
    assert fallback_items[0].attributes["clause_id"] == "C-02"
    assert fallback_items[0].attributes["retrieval_mode"] == "bm25_fallback"

    # Mocked /api/embed -> hybrid mode + required prefixes verified
    seen_inputs: list[str] = []

    def _embed_handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_inputs
        body = json.loads(request.content.decode("utf-8"))
        seen_inputs = body["input"]
        # Give query [1, 0] and align C-03 [1, 0], others [0, 1]
        vecs = [[1.0, 0.0]]
        for text in seen_inputs[1:]:
            vecs.append([1.0, 0.0] if "C-03" in text else [0.0, 1.0])
        return httpx.Response(200, json={"embeddings": vecs})

    hybrid_http = httpx.AsyncClient(transport=httpx.MockTransport(_embed_handler))
    hybrid_items = await retrieve_clauses(
        "CLM-SYN-002",
        "missing repair evidence human review",
        top_k=2,
        client=hybrid_http,
    )
    assert seen_inputs[0].startswith("task: search result | query: ")
    assert all(inp.startswith("title: none | text: ") for inp in seen_inputs[1:])
    assert hybrid_items[0].attributes["clause_id"] == "C-03"
    assert hybrid_items[0].attributes["retrieval_mode"] == "hybrid"


def test_consistency_zone_mismatch_raises_fraud_signal() -> None:
    evidences = [
        EvidenceItem(
            evidence_id="ev-form-claim-declaration",
            source_type="form",
            claim="Front bumper impact.",
            confidence=1.0,
            attributes={
                "declared_amount": 1850.0,
                "incident_date": "2026-11-17",
                "damage_zone": "avant",
                "damage_type": "collision",
            },
        ),
        EvidenceItem(
            evidence_id="ev-image-left-side-damage",
            source_type="image",
            claim="Left door damage.",
            confidence=0.9,
            attributes={"zone": "portiere avant gauche", "severity": "moderate"},
        ),
        EvidenceItem(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            claim="Estimate 1850 EUR.",
            confidence=0.99,
            attributes={
                "amount_eur": 1850,
                "estimate_date": "2026-11-18",
                "zone": "portiere avant gauche",
            },
        ),
    ]
    consistency, fraud = evaluate_consistency_and_fraud(evidences)
    assert consistency.status == "inconsistent"
    assert any("zone mismatch" in sig.lower() for sig in fraud.signals)
    assert 0.0 <= fraud.score <= 1.0


@pytest.mark.asyncio
async def test_specialist_low_quality_and_extraction_failed_propagate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    claim = {
        "claim_id": "CLM-SYN-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact."},
        "estimated_amount_eur": 1850,
        "attachments": ["damage-left-side.svg", "repair-estimate.txt"],
    }

    async def _low_quality_image(claim_id: str, image_path: str | None):
        return [], "low_quality"

    monkeypatch.setattr("backend.orchestrator.analyze_image", _low_quality_image)
    store, result = await process_claim(
        claim, llm_client=_offline_llm(), embed_client=_offline_http()
    )
    assert store is not None
    assert result.decision == "human_review"
    assert result.error_state == "low_quality"
    assert validate_citations(result.cited_evidence_ids, store) == (True, [])

    async def _failed_doc(claim_id: str, doc_path: str | None):
        return [], "extraction_failed"

    monkeypatch.undo()
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    monkeypatch.setattr("backend.orchestrator.analyze_document", _failed_doc)
    store2, result2 = await process_claim(
        claim, llm_client=_offline_llm(), embed_client=_offline_http()
    )
    assert store2 is not None
    assert result2.decision == "human_review"
    assert result2.error_state == "extraction_failed"
