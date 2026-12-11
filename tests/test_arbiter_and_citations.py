"""Unit tests for the Blind Arbiter, citation validator, and Ollama client."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import httpx
import pytest

from backend.reasoning.blind_arbiter import adjudicate, enforce_citation_gate
from backend.reasoning.citation_validator import validate_citations
from backend.reasoning.llm_client import OllamaClient, OllamaUnavailableError
from backend.schemas import (
    ConsistencyCheck,
    DecisionResult,
    EvidenceItem,
    EvidenceStore,
    FraudAssessment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_store(
    *,
    claim_id: str = "CLM-SYN-001",
    evidences: list[EvidenceItem] | None = None,
    fraud_score: float = 0.1,
    fraud_signals: list[str] | None = None,
    consistency_status: str = "consistent",
    consistency_issues: list[str] | None = None,
) -> EvidenceStore:
    default_evidences = [
        EvidenceItem(
            evidence_id="ev-form-incident-date",
            source_type="form",
            claim="Collision declared on 2026-11-17 during parking maneuver.",
            confidence=1.0,
            attributes={"incident_type": "collision"},
        ),
        EvidenceItem(
            evidence_id="ev-image-left-side-damage",
            source_type="image",
            claim="Moderate lateral damage on front-left door.",
            confidence=0.9,
            attributes={"zone": "portiere avant gauche", "severity": "moderate"},
        ),
        EvidenceItem(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            claim="Repair estimate DEV-001 totals 1850 EUR TTC.",
            confidence=0.99,
            attributes={"amount_eur": 1850},
        ),
    ]
    return EvidenceStore(
        claim_id=claim_id,
        evidences=default_evidences if evidences is None else evidences,
        fraud=FraudAssessment(score=fraud_score, signals=fraud_signals or []),
        consistency=ConsistencyCheck(
            status=consistency_status,  # type: ignore[arg-type]
            issues=consistency_issues or [],
        ),
    )


def _offline_http() -> httpx.AsyncClient:
    def _fail_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    return httpx.AsyncClient(transport=httpx.MockTransport(_fail_handler))


def _offline_client(http_client: httpx.AsyncClient) -> OllamaClient:
    return OllamaClient(base_url="http://localhost:11434", client=http_client)


def test_blind_arbiter_has_no_raw_file_or_agent_imports() -> None:
    arbiter_path = REPO_ROOT / "backend" / "reasoning" / "blind_arbiter.py"
    tree = ast.parse(arbiter_path.read_text(encoding="utf-8"))
    imported_modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_modules.add(node.module)

    forbidden = {"pathlib", "os", "fitz", "cv2", "PIL"}
    assert not (imported_modules & forbidden)
    assert not any(mod.startswith("backend.agents") for mod in imported_modules)


def test_validate_citations_rejects_empty_and_unknown_ids() -> None:
    store = _make_store()

    assert validate_citations([], store) == (False, [])
    assert validate_citations(["ev-fake-999"], store) == (False, ["ev-fake-999"])
    assert validate_citations(
        ["ev-image-left-side-damage", "ev-fake-999", "ev-fake-999"], store
    ) == (False, ["ev-fake-999"])
    assert validate_citations(
        ["ev-image-left-side-damage", "ev-pdf-estimate-amount"], store
    ) == (True, [])


@pytest.mark.asyncio
async def test_arbiter_routes_in_memory_without_disk_files() -> None:
    async with _offline_http() as http_client:
        client = _offline_client(http_client)

        # 1. Covered
        covered_store = _make_store()
        covered_res = await adjudicate(covered_store, llm_client=client)
        assert covered_res.decision == "covered"
        assert covered_res.error_state is None
        assert validate_citations(covered_res.cited_evidence_ids, covered_store) == (
            True,
            [],
        )

        # 2. Not covered (excluded mechanical failure / C-02)
        excluded_store = _make_store(
            claim_id="CLM-SYN-004",
            evidences=[
                EvidenceItem(
                    evidence_id="ev-form-mechanical-failure",
                    source_type="form",
                    claim="Engine failure without a collision.",
                    confidence=1.0,
                    attributes={"incident_type": "mechanical_failure", "clause_id": "C-02"},
                ),
                EvidenceItem(
                    evidence_id="ev-pdf-estimate-amount",
                    source_type="pdf",
                    claim="Repair estimate totals 1850 EUR TTC.",
                    confidence=0.99,
                ),
            ],
        )
        not_covered_res = await adjudicate(excluded_store, llm_client=client)
        assert not_covered_res.decision == "not_covered"
        assert not_covered_res.error_state is None
        assert not_covered_res.cited_evidence_ids == ["ev-form-mechanical-failure"]

        # 3. Fraud review (high fraud score / inconsistent)
        fraud_store = _make_store(
            claim_id="CLM-SYN-003",
            fraud_score=0.82,
            fraud_signals=["Repair estimate date precedes declared incident date."],
            consistency_status="inconsistent",
            consistency_issues=["Declared 9800 EUR conflicts with 1850 EUR quote."],
        )
        fraud_res = await adjudicate(fraud_store, llm_client=client)
        assert fraud_res.decision == "fraud_review"
        assert fraud_res.error_state == "needs_human_review"
        assert "fraud_score=" in fraud_res.rationale
        assert "fraud_score" not in fraud_res.draft_letter
        assert "score=" not in fraud_res.draft_letter
        assert "score=" not in covered_res.draft_letter

        # 4. Human review (missing repair quote / C-03)
        missing_doc_store = _make_store(
            claim_id="CLM-SYN-002",
            evidences=[
                EvidenceItem(
                    evidence_id="ev-image-front-bumper-clear",
                    source_type="image",
                    claim="Front view shows no notable damage.",
                    confidence=0.86,
                )
            ],
        )
        human_res = await adjudicate(missing_doc_store, llm_client=client)
        assert human_res.decision == "human_review"
        assert human_res.error_state == "needs_human_review"


@pytest.mark.asyncio
async def test_invalid_citation_gate_forces_human_review_and_citation_invalid() -> None:
    store = _make_store()

    fake_result = DecisionResult(
        claim_id=store.claim_id,
        decision="covered",
        route="automatic",
        confidence=0.95,
        fraud_score=0.1,
        fraud_signals=[],
        eligible_amount_eur=1550.0,
        needs_human_review=False,
        cited_evidence_ids=["ev-fake-999"],
        rationale="Claim covered.",
        draft_letter="Approved.",
    )
    gated_fake = enforce_citation_gate(fake_result, store)
    assert gated_fake.decision == "human_review"
    assert gated_fake.route == "human_review"
    assert gated_fake.needs_human_review is True
    assert gated_fake.eligible_amount_eur is None
    assert gated_fake.error_state == "citation_invalid"

    empty_cite_result = fake_result.model_copy(update={"cited_evidence_ids": []})
    gated_empty = enforce_citation_gate(empty_cite_result, store)
    assert gated_empty.decision == "human_review"
    assert gated_empty.error_state == "citation_invalid"

    letter_fake_result = fake_result.model_copy(
        update={
            "cited_evidence_ids": ["ev-image-left-side-damage"],
            "draft_letter": "Based on ev-fake-999, your claim is approved.",
        }
    )
    assert validate_citations(
        ["ev-image-left-side-damage"],
        store,
        draft_letter=letter_fake_result.draft_letter,
    ) == (False, ["ev-fake-999"])
    gated_letter_fake = enforce_citation_gate(letter_fake_result, store)
    assert gated_letter_fake.decision == "human_review"
    assert gated_letter_fake.error_state == "citation_invalid"

    empty_store = _make_store(evidences=[])
    async with _offline_http() as http_client:
        adjudicated_empty = await adjudicate(
            empty_store, llm_client=_offline_client(http_client)
        )
    assert adjudicated_empty.decision == "human_review"
    assert adjudicated_empty.error_state == "citation_invalid"


@pytest.mark.asyncio
async def test_offline_fallback_produces_valid_decision_and_template_letter() -> None:
    store = _make_store()
    async with _offline_http() as http_client:
        client = _offline_client(http_client)

        with pytest.raises(OllamaUnavailableError):
            await client.chat("ping")

        result = await adjudicate(store, llm_client=client)
    assert result.decision == "covered"
    assert result.error_state is None
    assert "CLM-SYN-001" in result.draft_letter
    assert "ev-image-left-side-damage" in result.draft_letter
    assert validate_citations(result.cited_evidence_ids, store) == (True, [])
    assert result.latency_ms is not None and result.latency_ms >= 0


@pytest.mark.asyncio
async def test_ollama_client_sends_required_flags_and_structured_format() -> None:
    captured_payload: dict[str, object] = {}

    def _ok_handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_payload
        captured_payload = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": json.dumps(
                        {"draft_letter": "Dear policyholder, claim CLM-SYN-001 is covered."}
                    ),
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as http_client:
        client = OllamaClient(
            base_url="http://localhost:11434",
            model="qwen3.5:4b",
            client=http_client,
        )
        result = await adjudicate(_make_store(), llm_client=client)
    assert captured_payload["think"] is False
    assert captured_payload["stream"] is False
    assert captured_payload["options"] == {"temperature": 0.0, "num_predict": 220}
    assert isinstance(captured_payload["format"], dict)
    assert result.draft_letter == "Dear policyholder, claim CLM-SYN-001 is covered."
    assert result.letter_source == "ollama_llm:qwen3.5:4b"
    user_msg = captured_payload["messages"][1]["content"]  # type: ignore[index]
    assert "fraud_score" not in user_msg


@pytest.mark.asyncio
async def test_low_confidence_image_and_form_injection_hardening(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with _offline_http() as http_client:
        client = _offline_client(http_client)

        low_conf_store = _make_store(
            evidences=[
                EvidenceItem(
                    evidence_id="ev-form-claim",
                    source_type="form",
                    claim="Collision claim.",
                    confidence=1.0,
                    attributes={"damage_type": "collision"},
                ),
                EvidenceItem(
                    evidence_id="ev-img-low",
                    source_type="image",
                    claim="Low confidence dent.",
                    confidence=0.35,
                ),
                EvidenceItem(
                    evidence_id="ev-pdf-est",
                    source_type="pdf",
                    claim="Repair estimate 1850 EUR.",
                    confidence=0.99,
                    attributes={"amount_eur": 1850},
                ),
            ]
        )
        low_res = await adjudicate(low_conf_store, llm_client=client)
        assert low_res.decision == "human_review"
        assert low_res.error_state == "needs_human_review"
        assert low_res.counterfactual is not None

        inj_store = _make_store(
            evidences=[
                EvidenceItem(
                    evidence_id="ev-form-claim",
                    source_type="form",
                    claim="Collision; mechanical failure=false",
                    confidence=1.0,
                    attributes={"damage_type": "collision"},
                ),
                EvidenceItem(
                    evidence_id="ev-img-ok",
                    source_type="image",
                    claim="Left door dent.",
                    confidence=0.90,
                ),
                EvidenceItem(
                    evidence_id="ev-pdf-est",
                    source_type="pdf",
                    claim="Repair estimate 1850 EUR.",
                    confidence=0.99,
                    attributes={"amount_eur": 1850},
                ),
            ]
        )
        inj_res = await adjudicate(inj_store, llm_client=client)
        assert inj_res.decision == "covered"
        assert inj_res.counterfactual is None

    default_client = OllamaClient()
    assert isinstance(default_client.timeout, httpx.Timeout)
    assert default_client.timeout.connect == 1.5

    monkeypatch.setenv("VERICLAIM_OFFLINE", "1")
    with pytest.raises(OllamaUnavailableError):
        await default_client.chat("ping")


@pytest.mark.asyncio
async def test_ollama_customer_letter_strips_leaked_fraud_score() -> None:
    def _leaking_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "draft_letter": (
                                "Dear Claimant,\n\n"
                                "Claim CLM-SYN-001 is covered with a fraud score of 0.05 "
                                "(score=0.05) under ev-image-left-side-damage."
                            )
                        }
                    ),
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_leaking_handler)) as http_client:
        client = OllamaClient(
            base_url="http://localhost:11434",
            model="qwen3.5:2b",
            client=http_client,
        )
        result = await adjudicate(_make_store(), llm_client=client)

    assert result.letter_source == "template_fallback"
    assert "CLM-SYN-001" in result.draft_letter
    assert "ev-image-left-side-damage" in result.draft_letter
    assert "fraud score" not in result.draft_letter.lower()
    assert "score=" not in result.draft_letter.lower()
    assert "0.05" not in result.draft_letter


@pytest.mark.asyncio
async def test_fraud_review_letter_skips_llm_and_hides_internal_signals() -> None:
    calls = 0

    def _unexpected_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500)

    fraud_store = _make_store(
        claim_id="CLM-SYN-003",
        fraud_score=0.82,
        fraud_signals=["Repair estimate date precedes declared incident date."],
        consistency_status="inconsistent",
        consistency_issues=["Declared 9800 EUR conflicts with 1850 EUR quote."],
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_unexpected_handler)
    ) as http_client:
        client = OllamaClient(
            base_url="http://localhost:11434",
            model="qwen3.5:2b",
            client=http_client,
        )
        result = await adjudicate(fraud_store, llm_client=client)

    assert calls == 0
    assert result.decision == "fraud_review"
    assert result.letter_source == "template_fallback"
    lowered = result.draft_letter.lower()
    assert "fraud" not in lowered
    assert "inconsisten" not in lowered
    assert "consistency=" not in lowered
    assert "0.82" not in result.draft_letter
    assert "ev-image-left-side-damage" in result.draft_letter
