from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.document import DocumentFields, FieldSource, RepairOperation


def _source(field: str = "total_amount", excerpt: str = "Grand Total: 1850 EUR") -> dict[str, str]:
    return {"field": field, "excerpt": excerpt}


def test_document_fields_allow_missing_information_without_currency_defaults() -> None:
    fields = DocumentFields()
    assert fields.document_reference is None
    assert fields.document_date is None
    assert fields.total_amount is None
    assert fields.currency is None
    assert fields.operations == []


def test_document_fields_validate_decimal_date_currency_and_sources() -> None:
    fields = DocumentFields(
        document_reference="DEV-001",
        document_date="2026-11-18",
        total_amount="1850.25",
        currency="EUR",
        amount_semantics="including_tax",
        field_sources=[
            _source("document_reference", "Reference: DEV-001"),
            _source("document_date", "Date du devis: 2026-11-18"),
            _source("total_amount"),
            _source("currency"),
            _source("amount_semantics"),
        ],
    )
    assert fields.document_date == date(2026, 11, 18)
    assert fields.total_amount == Decimal("1850.25")
    assert fields.currency == "EUR"


@pytest.mark.parametrize("amount", ["NaN", "Infinity", -1, True, "not-a-number"])
def test_rejects_non_finite_negative_or_invalid_amounts(amount: object) -> None:
    with pytest.raises(ValidationError):
        DocumentFields(total_amount=amount)


@pytest.mark.parametrize("currency", ["eur", "EU", "EURO", "1US", "€"])
def test_rejects_non_iso_currency_values(currency: str) -> None:
    with pytest.raises(ValidationError):
        DocumentFields(currency=currency)


def test_requires_a_source_excerpt_for_every_extracted_field() -> None:
    with pytest.raises(ValidationError, match="require source excerpts"):
        DocumentFields(document_reference="DEV-001")


def test_document_contract_rejects_extra_provider_fields() -> None:
    with pytest.raises(ValidationError):
        DocumentFields.model_validate({"evidence_id": "ev-gemini-made-this"})


def test_operation_preserves_decimal_and_page_excerpt() -> None:
    operation = RepairOperation(
        description="Replace left door",
        amount="125.50",
        currency="EUR",
        source_excerpt="Operation: Replace left door 125.50 EUR",
        page=2,
    )
    assert operation.amount == Decimal("125.50")
    assert operation.page == 2


def test_field_source_requires_nonblank_excerpt_and_positive_page() -> None:
    with pytest.raises(ValidationError):
        FieldSource(field="total_amount", excerpt="  ")
    with pytest.raises(ValidationError):
        FieldSource(field="total_amount", excerpt="Total 5 EUR", page=0)
