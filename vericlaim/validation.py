"""Validate the synthetic claim and its policy before any agent reads files."""
from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, ValidationError


def _iso_day(value: str) -> str:
    # The downstream rules compare dates as YYYY-MM-DD strings.
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected a date in YYYY-MM-DD format")
    return value


Day = Annotated[str, AfterValidator(_iso_day)]
Amount = Annotated[float, Field(ge=0, allow_inf_nan=False)]
NonBlank = Annotated[str, Field(pattern=r"\S")]


class Incident(BaseModel):
    date: Day
    type: Literal["collision", "mechanical_failure"]
    # Missing descriptions are handled by the C-03 evidence check.
    description: str | None = None


class Claim(BaseModel):
    claim_id: NonBlank
    policy_id: NonBlank
    incident: Incident
    estimated_amount_eur: Amount
    attachments: list[NonBlank]


class Policy(BaseModel):
    policy_id: NonBlank
    effective_from: Day
    effective_to: Day
    coverage: list[NonBlank]
    deductible_eur: Amount


def validate_inputs(claim: dict, policy: dict) -> list[str]:
    problems = []
    for name, model, data in (("claim", Claim, claim), ("policy", Policy, policy)):
        try:
            model.model_validate(data, strict=True)
        except ValidationError as exc:
            for error in exc.errors():
                field = ".".join([name, *map(str, error["loc"])])
                problems.append(f"{field}: {error['msg']}")
    if problems:
        return problems
    if policy["policy_id"] != claim["policy_id"]:
        problems.append("policy does not match the claim's policy_id")
    if policy["effective_from"] > policy["effective_to"]:
        problems.append("policy.effective_to precedes policy.effective_from")
    return problems
