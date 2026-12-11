from datetime import date
from decimal import Decimal
import re
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Incident(BaseModel):
    date: date
    type: Text
    description: Text

    @field_validator("date", mode="before")
    @classmethod
    def date_format(cls, value):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use YYYY-MM-DD.")
        return value


class Claim(BaseModel):
    claim_id: Text
    policy_id: Text
    incident: Incident
    estimated_amount_eur: Decimal = Field(ge=0, le=Decimal("1000000000"))

    @field_validator("estimated_amount_eur", mode="before")
    @classmethod
    def numeric(cls, value):
        if type(value) not in (Decimal, int, float):
            raise ValueError("Provide a JSON number.")
        return value
