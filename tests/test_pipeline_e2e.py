"""End-to-end tests for the VeriClaim pipeline, policies, citations, and perturbations."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from backend.agents.contract_rag import parse_contract_clauses, retrieve_clauses
from backend.agents.form_agent import analyze_form
from backend.orchestrator import process_claim
from backend.reasoning.blind_arbiter import adjudicate
from backend.reasoning.citation_validator import validate_citations
from backend.reasoning.consistency_and_fraud import evaluate_consistency_and_fraud
from backend.reasoning.llm_client import OllamaClient
from backend.schemas import (
    ConsistencyCheck,
    EvidenceItem,
    EvidenceStore,
    FraudAssessment,
    validate_against_contract,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
_SYNTHETIC_CLAIMS_PATH = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


def _offline_http() -> httpx.AsyncClient:
    def _fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Offline test", request=request)

    return httpx.AsyncClient(transport=httpx.MockTransport(_fail))


def _offline_llm() -> OllamaClient:
    return OllamaClient(
        base_url="http://127.0.0.1:59999",
        client=_offline_http(),
    )


def _load_synthetic_claim(claim_id: str) -> dict:
    claims = json.loads(_SYNTHETIC_CLAIMS_PATH.read_text(encoding="utf-8"))
    return next(c for c in claims if c["claim_id"] == claim_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("claim_id", "expected_decision", "expected_route"),
    [
        ("CLM-SYN-001", "covered", "automatic"),
        ("CLM-SYN-002", "human_review", "human_review"),
        ("CLM-SYN-003", "fraud_review", "fraud_review"),
        ("CLM-SYN-004", "not_covered", "automatic"),
    ],
)
async def test_e2e_synthetic_dataset_matches_expected_outcomes(
    monkeypatch: pytest.MonkeyPatch,
    claim_id: str,
    expected_decision: str,
    expected_route: str,
) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    claim = _load_synthetic_claim(claim_id)

    store, result = await process_claim(
        claim,
        base_dir=_SYNTHETIC_CLAIMS_PATH.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
    )

    assert store is not None
    validate_against_contract(store)
    assert validate_citations(
        result.cited_evidence_ids, store, draft_letter=result.draft_letter
    ) == (True, [])
    assert result.decision == expected_decision
    assert result.route == expected_route
    assert 0.0 <= result.confidence <= 1.0
    assert result.latency_ms is not None and result.latency_ms >= 0

    if claim_id == "CLM-SYN-001":
        assert result.fraud_score < 0.3
        assert result.eligible_amount_eur == 1550.0
        assert result.needs_human_review is False
        assert result.error_state is None
        assert "ev-contract-c01" in result.cited_evidence_ids
        assert "ev-contract-c05" in result.cited_evidence_ids
        assert "ev-contract-c04" not in result.cited_evidence_ids
        assert "ev-contract-c02" not in result.cited_evidence_ids
    elif claim_id == "CLM-SYN-002":
        assert result.needs_human_review is True
        assert result.error_state == "needs_human_review"
        assert "ev-contract-c03" in result.cited_evidence_ids
        assert "ev-contract-c02" not in result.cited_evidence_ids
    elif claim_id == "CLM-SYN-003":
        assert result.needs_human_review is True
        assert result.error_state == "needs_human_review"
        assert 0.6 <= result.fraud_score <= 0.95
        assert len(result.fraud_signals) >= 2
        assert "ev-contract-c04" in result.cited_evidence_ids
        assert "ev-contract-c02" not in result.cited_evidence_ids
    elif claim_id == "CLM-SYN-004":
        assert result.needs_human_review is False
        assert result.error_state is None
        assert result.fraud_score < 0.3
        assert "ev-contract-c02" in result.cited_evidence_ids


@pytest.mark.asyncio
async def test_e2e_sample_demo_claim_produces_three_distinct_images(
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

    image_items = [e for e in store.evidences if e.source_type == "image"]
    image_ids = [e.evidence_id for e in image_items]
    assert len(image_items) == 3
    assert len(set(image_ids)) == 3
    assert result.decision == "covered"
    assert result.eligible_amount_eur == 1550.0
    assert validate_citations(
        result.cited_evidence_ids, store, draft_letter=result.draft_letter
    ) == (True, [])


@pytest.mark.asyncio
async def test_missing_image_with_valid_estimate_routes_to_human_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    claim = {
        "claim_id": "CLM-SYN-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact while parking.",
        },
        "estimated_amount_eur": 1850,
        "attachments": ["../sample-claim/repair-estimate.txt"],
    }
    store, result = await process_claim(
        claim,
        base_dir=_SYNTHETIC_CLAIMS_PATH.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
    )
    assert store is not None
    assert store.consistency.status == "ambiguous"
    assert result.decision == "human_review"
    assert result.route == "human_review"
    assert result.needs_human_review is True


@pytest.mark.asyncio
async def test_unsupported_gif_attachment_returns_invalid_input() -> None:
    claim = {
        "claim_id": "CLM-GIF-001",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact while parking.",
        },
        "estimated_amount_eur": 1850,
        "attachments": ["damage.gif", "../sample-claim/repair-estimate.txt"],
    }
    store, result = await process_claim(
        claim,
        base_dir=_SYNTHETIC_CLAIMS_PATH.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
    )
    assert store is None
    assert result.decision == "human_review"
    assert result.error_state == "invalid_input"


@pytest.mark.asyncio
async def test_non_covering_policy_routes_to_not_covered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    claim = {
        "claim_id": "CLM-SYN-001",
        "policy_id": "POL-SYN-AUTO-004",  # third_party_liability only
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact while parking.",
        },
        "estimated_amount_eur": 1850,
        "attachments": [
            "../sample-claim/damage-left-side.svg",
            "../sample-claim/repair-estimate.txt",
        ],
    }
    store, result = await process_claim(
        claim,
        base_dir=_SYNTHETIC_CLAIMS_PATH.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
    )
    assert store is not None
    assert result.decision == "not_covered"
    assert result.route == "automatic"
    assert result.eligible_amount_eur is None


@pytest.mark.asyncio
async def test_expired_policy_routes_to_not_covered_or_human_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:59999")
    # POL-SYN-AUTO-003 is effective 2026-06-01..2026-12-31; test incident in 2026-03-01
    claim = {
        "claim_id": "CLM-SYN-001",
        "policy_id": "POL-SYN-AUTO-003",
        "incident": {
            "date": "2026-03-01",
            "type": "collision",
            "description": "Lateral impact while parking.",
        },
        "estimated_amount_eur": 1850,
        "attachments": [
            "../sample-claim/damage-left-side.svg",
            "../sample-claim/repair-estimate.txt",
        ],
    }
    store, result = await process_claim(
        claim,
        base_dir=_SYNTHETIC_CLAIMS_PATH.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
    )
    assert store is not None
    assert result.decision in ("not_covered", "human_review")


@pytest.mark.asyncio
async def test_malformed_and_empty_claims_return_invalid_input() -> None:
    for bad_claim in [
        {},
        {"claim_id": "CLM-BAD-1"},
        {
            "claim_id": "CLM-BAD-2",
            "incident": {"date": "not-a-date", "type": "collision"},
            "estimated_amount_eur": 500,
        },
        {
            "claim_id": "CLM-BAD-3",
            "incident": {"date": "2026-11-17", "type": "collision"},
            "estimated_amount_eur": -100,
        },
    ]:
        store, result = await process_claim(bad_claim, llm_client=_offline_llm())
        assert store is None
        assert result.decision == "human_review"
        assert result.error_state == "invalid_input"


@pytest.mark.asyncio
async def test_form_agent_normalizes_french_and_compound_zone_fields() -> None:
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

    compound_claim = {
        "claim_id": "CLM-ZONE-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Front-left fender dent while parking.",
        },
        "estimated_amount_eur": 1850,
    }
    z_items, z_err = await analyze_form(compound_claim)
    assert z_err is None
    assert z_items[0].attributes["damage_zone"] == "lateral gauche"

    consistency, fraud = evaluate_consistency_and_fraud(
        [
            z_items[0],
            EvidenceItem(
                evidence_id="ev-img-01",
                source_type="image",
                claim="Front-left door damage.",
                confidence=0.9,
                attributes={"damage_zone": "portiere avant gauche", "severity": "moderate"},
            ),
            EvidenceItem(
                evidence_id="ev-pdf-01",
                source_type="pdf",
                claim="Estimate 1850 EUR.",
                confidence=0.99,
                attributes={
                    "amount_eur": 1850,
                    "estimate_date": "2026-11-18",
                    "zone": "aile avant gauche et portiere avant gauche",
                },
            ),
        ]
    )
    assert consistency.status == "consistent"
    assert fraud.signals == []


@pytest.mark.asyncio
async def test_negated_mechanical_failure_does_not_trigger_c02_exclusion() -> None:
    store = EvidenceStore(
        claim_id="CLM-NEG-001",
        evidences=[
            EvidenceItem(
                evidence_id="ev-form-claim-declaration",
                source_type="form",
                claim="Collision damage reported; not a mechanical failure.",
                confidence=1.0,
                attributes={"damage_type": "collision"},
            ),
            EvidenceItem(
                evidence_id="ev-img-01",
                source_type="image",
                claim="Left door damage.",
                confidence=0.9,
            ),
            EvidenceItem(
                evidence_id="ev-pdf-01",
                source_type="pdf",
                claim="Repair estimate 1850 EUR.",
                confidence=0.99,
                attributes={"amount_eur": 1850},
            ),
            EvidenceItem(
                evidence_id="ev-contract-c01",
                source_type="contract",
                claim="C-01 Collision damage covered.",
                confidence=0.9,
                attributes={"clause_id": "C-01"},
            ),
        ],
        fraud=FraudAssessment(score=0.05, signals=[]),
        consistency=ConsistencyCheck(status="consistent", issues=[]),
    )
    result = await adjudicate(store, llm_client=_offline_llm())
    assert result.decision == "covered"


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

    offline_items = await retrieve_clauses(
        "CLM-SYN-004",
        "mechanical failure without collision excluded",
        top_k=2,
        client=_offline_http(),
    )
    assert len(offline_items) == 2
    assert offline_items[0].attributes["clause_id"] == "C-02"
    assert offline_items[0].attributes["retrieval_mode"] == "bm25_fallback"

    seen_inputs: list[str] = []

    def _embed_handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_inputs
        body = json.loads(request.content.decode("utf-8"))
        seen_inputs = body["input"]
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
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {
            "date": "2026-11-17",
            "type": "collision",
            "description": "Lateral impact.",
        },
        "estimated_amount_eur": 1850,
        "attachments": [
            "../sample-claim/damage-left-side.svg",
            "../sample-claim/repair-estimate.txt",
        ],
    }

    async def _low_quality_image(claim_id: str, image_path: str | None, **kwargs):
        return [], "low_quality"

    monkeypatch.setattr("backend.orchestrator.analyze_image", _low_quality_image)
    store, result = await process_claim(
        claim,
        base_dir=_SYNTHETIC_CLAIMS_PATH.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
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
        claim,
        base_dir=_SYNTHETIC_CLAIMS_PATH.parent,
        llm_client=_offline_llm(),
        embed_client=_offline_http(),
    )
    assert store2 is not None
    assert result2.decision == "human_review"
    assert result2.error_state == "extraction_failed"
