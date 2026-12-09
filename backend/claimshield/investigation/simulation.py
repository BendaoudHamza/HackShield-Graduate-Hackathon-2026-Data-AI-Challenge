from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import HTTPException
from pydantic import Field
from ..policy.coverage import Scenario
from ..models import Text

Correctable = Literal[
    "incident_date", "incident_type", "repair_amount_eur", "deductible_eur"
]


class Correction(Scenario):
    verification_sources: dict[Correctable, list[Text]] = Field(default_factory=dict)


def checked_scenario(body, store):
    changes = body.model_dump(exclude_unset=True, exclude={"verification_sources"})
    for field, ids in body.verification_sources.items():
        try:
            evidence = store.resolve(ids)
        except ValueError:
            raise HTTPException(422, "citation_invalid") from None
        if field not in changes or changes[field] is None:
            raise HTTPException(422, "correction_value_required")
        expected = changes[field]
        if isinstance(expected, date):
            expected = expected.isoformat()
        for e in evidence:
            value = e.attributes.get("value")
            source = {
                "deductible_eur": {"contract"},
                "repair_amount_eur": {"pdf"},
                "incident_date": {"form", "pdf", "audio"},
                "incident_type": {"form", "audio"},
            }[field]
            valid = e.attributes.get("field") == field
            if (
                field == "deductible_eur"
                and e.attributes.get("field") == "coverage"
                and isinstance(value, dict)
            ):
                value = value.get("deductible_eur")
                valid = True
            if field.endswith("_eur"):
                try:
                    value = Decimal(str(value))
                except ArithmeticError:
                    valid = False
            if not valid or e.source_type not in source or value != expected:
                raise HTTPException(422, "correction_not_supported_by_citation")
    return Scenario.model_validate(changes)
