import pytest
from pydantic import ValidationError

from app.agents.form_agent import extract_form_evidence
from app.orchestration.evidence_adapter import DuplicateEvidenceError, adapt_evidence
from app.schemas.claim import Claim
from app.schemas.classification import SemanticCategory
from app.schemas.evidence import Evidence


def _claim(incident_type: str = "collision", description: str = "Lateral impact while parking.") -> Claim:
    return Claim.model_validate({
        "claim_id": "CLM-ADAPTER-01",
        "policy_id": "POL-ADAPTER-01",
        "incident": {"type": incident_type, "date": "2026-11-17", "description": description},
        "estimated_amount_eur": 9800,
        "attachments": [],
    })


def _observation(
    identifier: str, source_type: str, source_ref: str, **attributes: object,
) -> Evidence:
    return Evidence(
        evidence_id=identifier, source_type=source_type, source_ref=source_ref,
        claim=f"Observation {identifier}.", confidence=0.9, attributes=attributes,
    )


def test_adapts_amounts_and_dates_while_preserving_all_original_fields_and_provenance() -> None:
    claim = _claim()
    evidence = [
        *extract_form_evidence(claim),
        _observation(
            "ev-estimate-date", "pdf", "estimate.txt#document_date",
            document_date="2026-11-18", grounding="verified",
        ),
        _observation(
            "ev-estimate-amount", "pdf", "estimate.txt#total_amount",
            amount=1850, currency="EUR", amount_semantics="including_tax", grounding="verified",
        ),
        _observation(
            "ev-other-amount", "pdf", "other.txt#total_amount",
            amount=2100, currency="EUR", amount_semantics="including_tax", grounding="verified",
        ),
    ]
    before = [item.model_dump() for item in evidence]
    categories = dict.fromkeys(("estimate.txt", "other.txt"), SemanticCategory.REPAIR_ESTIMATE)

    result = adapt_evidence(claim, evidence, document_categories=categories)

    assert result.claim_id == claim.claim_id
    assert [item.evidence_id for item in result.evidences] == [item.evidence_id for item in evidence]
    for original, adapted in zip(evidence, result.evidences, strict=True):
        assert adapted.source_type == original.source_type
        assert adapted.source_ref == original.source_ref
        assert adapted.claim == original.claim
        assert adapted.confidence == original.confidence
        assert original.attributes.items() <= adapted.attributes.items()
    assert [item.attributes.get("estimated_amount_eur") for item in result.evidences if "estimated_amount_eur" in item.attributes] == [9800]
    assert result.evidences[-3].attributes["estimate_date"] == "2026-11-18"
    assert result.evidences[-2].attributes["amount_eur"] == 1850
    assert result.evidences[-1].attributes["amount_eur"] == 2100
    assert [item.model_dump() for item in evidence] == before
    assert result == adapt_evidence(claim, evidence, document_categories=categories)


@pytest.mark.parametrize(("category", "anchor", "currency", "semantics", "grounding"), [
    (SemanticCategory.INVOICE, "total_amount", "EUR", "including_tax", "verified"),
    (None, "total_amount", "EUR", "including_tax", "verified"),
    (SemanticCategory.REPAIR_ESTIMATE, "operation-1", "EUR", "including_tax", "verified"),
    (SemanticCategory.REPAIR_ESTIMATE, "total_amount", "USD", "including_tax", "verified"),
    (SemanticCategory.REPAIR_ESTIMATE, "total_amount", None, "including_tax", "verified"),
    (SemanticCategory.REPAIR_ESTIMATE, "total_amount", "EUR", "excluding_tax", "verified"),
    (SemanticCategory.REPAIR_ESTIMATE, "total_amount", "EUR", "unspecified", "verified"),
    (SemanticCategory.REPAIR_ESTIMATE, "total_amount", "EUR", "including_tax", "model_reported"),
])
def test_unsupported_amount_mappings_leave_original_observation_available(
    category, anchor, currency, semantics, grounding,
) -> None:
    evidence = _observation(
        "ev-document-amount", "pdf", f"document.txt#{anchor}",
        amount=1850, currency=currency, amount_semantics=semantics, grounding=grounding,
    )
    categories = {"document.txt": category} if category is not None else {}
    result = adapt_evidence(_claim(), [evidence], document_categories=categories)
    assert result.evidences[0].attributes == evidence.attributes


def test_invoice_date_is_not_an_estimate_date() -> None:
    date = _observation(
        "ev-invoice-date", "pdf", "invoice.txt#document_date",
        document_date="2026-11-18", grounding="verified",
    )
    result = adapt_evidence(_claim(), [date], document_categories={"invoice.txt": SemanticCategory.INVOICE})
    assert result.evidences[0].attributes == date.attributes


@pytest.mark.parametrize(("description", "collision", "side"), [
    ("Engine failure without a collision.", False, None),
    ("The engine failed.", None, None),
    ("Not without a collision.", None, None),
    ("Front impact at low speed.", None, "front"),
    ("Front impact or possibly rear damage.", None, None),
])
def test_only_explicit_form_statements_add_missing_facts(description, collision, side) -> None:
    claim = _claim(incident_type="mechanical_failure", description=description)
    evidence = extract_form_evidence(claim)
    evidence.append(_observation("ev-dent", "image", "car.png", damage_class="dent", bbox_xyxy=[1, 1, 2, 2]))
    adapted = adapt_evidence(claim, evidence)
    form = next(item for item in adapted.evidences if "incident_description" in item.attributes)
    assert form.attributes.get("collision_reported") is collision
    assert form.attributes.get("damage_side") == side
    assert "damage_side" not in adapted.evidences[-1].attributes
    assert "collision_reported" not in adapted.evidences[-1].attributes


def test_duplicates_coalesce_only_when_exactly_identical() -> None:
    evidence = extract_form_evidence(_claim())[0]
    identical = Evidence.model_validate(evidence.model_dump())
    assert len(adapt_evidence(_claim(), [evidence, identical]).evidences) == 1

    conflicting = evidence.model_copy(update={"claim": "Conflicting observation."})
    with pytest.raises(DuplicateEvidenceError):
        adapt_evidence(_claim(), [evidence, conflicting])


def test_revalidates_modified_evidence_and_rejects_conflicting_aliases() -> None:
    evidence = extract_form_evidence(_claim())[0]
    with pytest.raises(ValidationError):
        adapt_evidence(_claim(), [evidence.model_copy(update={"confidence": float("nan")})])

    conflicting = _observation(
        "ev-conflict", "form", "claim:CLM-ADAPTER-01#/estimated_amount_eur",
        amount_eur=100, estimated_amount_eur=200, currency="EUR",
    )
    with pytest.raises(ValueError, match="conflicts with the original"):
        adapt_evidence(_claim(), [conflicting])
