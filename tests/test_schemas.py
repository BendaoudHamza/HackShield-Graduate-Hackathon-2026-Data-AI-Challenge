"""Unit tests for VeriClaim schemas, JSON Schema contract validation, and stub agents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.agents.document_agent import analyze_document
from backend.agents.image_agent import analyze_image
from backend.schemas import (
    ConsistencyCheck,
    DecisionResult,
    EvidenceItem,
    EvidenceStore,
    FraudAssessment,
    validate_against_contract,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_valid_evidence_store_passes_pydantic_and_contract() -> None:
    store = EvidenceStore(
        claim_id="CLM-SYN-001",
        domain="auto",
        evidences=[
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref="claims.json#/CLM-SYN-001/incident/date",
                claim="Declared collision date is 2026-11-17.",
                confidence=1.0,
                attributes={"incident_date": "2026-11-17"},
            ),
            EvidenceItem(
                evidence_id="ev-image-left-side-damage",
                source_type="image",
                claim="Moderate lateral damage on front-left door.",
                confidence=0.9,
            ),
        ],
        fraud=FraudAssessment(score=0.12, signals=[]),
        consistency=ConsistencyCheck(status="consistent", issues=[]),
    )

    validate_against_contract(store)

    sample_path = REPO_ROOT / "data" / "sample-claim" / "expected-evidence-store.json"
    sample_store = EvidenceStore.model_validate(
        json.loads(sample_path.read_text(encoding="utf-8"))
    )
    validate_against_contract(sample_store)


@pytest.mark.parametrize(
    "bad_id",
    ["bad_id", "ev_underscore", "image-01", "ev-", "EV-UPPER"],
)
def test_invalid_evidence_id_raises_validation_error(bad_id: str) -> None:
    with pytest.raises(ValidationError):
        EvidenceItem(
            evidence_id=bad_id,
            source_type="image",
            claim="Front-left door damage.",
            confidence=0.8,
        )


@pytest.mark.parametrize("bad_confidence", [1.5, -0.1, float("nan")])
def test_out_of_range_confidence_raises_validation_error(bad_confidence: float) -> None:
    with pytest.raises(ValidationError):
        EvidenceItem(
            evidence_id="ev-image-door",
            source_type="image",
            claim="Front-left door damage.",
            confidence=bad_confidence,
        )


def test_wrong_domain_raises_validation_error() -> None:
    with pytest.raises(ValidationError):
        EvidenceStore(
            claim_id="CLM-SYN-001",
            domain="home",  # type: ignore[arg-type]
            evidences=[],
            fraud=FraudAssessment(score=0.1, signals=[]),
            consistency=ConsistencyCheck(status="consistent", issues=[]),
        )


def test_invalid_source_type_raises_validation_error() -> None:
    with pytest.raises(ValidationError):
        EvidenceItem(
            evidence_id="ev-unknown-source",
            source_type="video",  # type: ignore[arg-type]
            claim="Dashcam clip.",
            confidence=0.5,
        )


def test_decision_result_model() -> None:
    result = DecisionResult(
        claim_id="CLM-SYN-001",
        decision="covered",
        route="automatic",
        confidence=0.95,
        fraud_score=0.05,
        fraud_signals=[],
        eligible_amount_eur=1550.0,
        needs_human_review=False,
        cited_evidence_ids=["ev-image-left-side-damage", "ev-pdf-estimate-amount"],
        rationale="Collision damage matches estimate and policy coverage.",
        draft_letter="Your claim CLM-SYN-001 has been approved.",
        latency_ms=42.5,
    )
    assert result.error_state is None
    assert result.decision == "covered"
    submission = result.to_submission_dict()
    assert submission["eligible_amount_eur"] == 1550.0
    assert submission["citations"] == [
        "ev-image-left-side-damage",
        "ev-pdf-estimate-amount",
    ]


@pytest.mark.asyncio
async def test_stub_agents_return_valid_evidence_for_synthetic_claims() -> None:
    claims_path = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
    claims = json.loads(claims_path.read_text(encoding="utf-8"))

    for entry in claims:
        claim_id = entry["claim_id"]
        attachments: list[str] = entry["attachments"]
        image_path = next((a for a in attachments if a.endswith(".svg")), None)
        doc_path = next((a for a in attachments if a.endswith(".txt")), None)

        img_items, img_err = await analyze_image(claim_id, image_path)
        doc_items, doc_err = await analyze_document(claim_id, doc_path)

        assert all(isinstance(item, EvidenceItem) for item in img_items)
        assert all(isinstance(item, EvidenceItem) for item in doc_items)

        store = EvidenceStore(
            claim_id=claim_id,
            evidences=[*img_items, *doc_items],
            fraud=FraudAssessment(score=0.0, signals=[]),
            consistency=ConsistencyCheck(status="consistent", issues=[]),
        )
        validate_against_contract(store)

        if claim_id == "CLM-SYN-002":
            assert doc_items == []
            assert doc_err == "needs_human_review"
            assert len(img_items) == 1
            assert img_err is None
        elif claim_id == "CLM-SYN-004":
            assert img_items == []
            assert img_err is None
            assert len(doc_items) == 1
            assert doc_err is None
        else:
            assert len(img_items) >= 1
            assert img_err is None
            assert len(doc_items) >= 1
            assert doc_err is None


@pytest.mark.asyncio
async def test_stub_agents_handle_demo_and_unknown_claims() -> None:
    demo_imgs, demo_img_err = await analyze_image(
        "CLM-DEMO-001", "data/sample-claim/damage-left-side.svg"
    )
    demo_docs, demo_doc_err = await analyze_document(
        "CLM-DEMO-001", "data/sample-claim/repair-estimate.txt"
    )
    assert len(demo_imgs) == 1
    assert demo_img_err is None
    assert len(demo_docs) == 1
    assert demo_doc_err is None

    unk_imgs, unk_img_err = await analyze_image("CLM-UNKNOWN-999", "foo.png")
    unk_docs, unk_doc_err = await analyze_document("CLM-UNKNOWN-999", "bar.pdf")
    assert unk_imgs == [] and unk_img_err == "extraction_failed"
    assert unk_docs == [] and unk_doc_err == "extraction_failed"
