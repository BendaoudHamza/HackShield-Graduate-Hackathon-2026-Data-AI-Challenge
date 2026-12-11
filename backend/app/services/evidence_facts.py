from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Generic, TypeVar

from app.schemas.claim_evidence import ClaimEvidence, ClaimEvidenceInput

T = TypeVar("T")


@dataclass(frozen=True)
class Fact(Generic[T]):
    value: T
    ids: tuple[str, ...]


def parse_date(value: object) -> date | None:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def parse_money(value: object) -> Decimal | None:
    if type(value) not in (int, float, Decimal):
        return None
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
        return None
    return amount


def read_fact(
    data: ClaimEvidenceInput, source: str, key: str, parse: Callable[[object], T | None],
    *, evidence: Iterable[ClaimEvidence] | None = None,
) -> Fact[T] | None:
    values: dict[T, list[str]] = {}
    for item in data.evidences if evidence is None else evidence:
        if item.source_type == source and key in item.attributes and item.confidence > 0:
            value = parse(item.attributes[key])
            if value is None:
                return None
            values.setdefault(value, []).append(item.evidence_id)
    if len(values) != 1:
        return None
    value, ids = next(iter(values.items()))
    return Fact(value, tuple(ids))


def estimate_evidence(data: ClaimEvidenceInput) -> list[ClaimEvidence]:
    documents: dict[str, list[ClaimEvidence]] = {}
    for item in data.evidences:
        if item.source_type == "pdf" and item.confidence > 0 and (
            "amount_eur" in item.attributes or "estimate_date" in item.attributes
        ):
            source = item.source_ref.partition("#")[0] if item.source_ref else ""
            documents.setdefault(source or item.evidence_id, []).append(item)
    return next(iter(documents.values())) if len(documents) == 1 else []


def evidence_ids(*facts: Fact | None) -> list[str]:
    return list(dict.fromkeys(evidence_id for fact in facts if fact for evidence_id in fact.ids))
