from decimal import Decimal

from app.schemas.claim_evidence import ClaimEvidenceInput
from app.schemas.fraud_analysis import FraudAnalysisResult, FraudSignal
from app.services.evidence_facts import (
    estimate_evidence,
    evidence_ids,
    parse_date,
    parse_money,
    read_fact,
)

_REVIEW_THRESHOLD = 0.70
_AMOUNT_GAP = Decimal("0.30")
_DATE_POINTS = 45
_AMOUNT_POINTS = 35


def analyze_fraud(data: ClaimEvidenceInput) -> FraudAnalysisResult:
    """Score observable contradictions in the synthetic collision workflow."""
    event = read_fact(data, "form", "incident_type", str_or_none)
    collision = read_fact(data, "form", "collision_reported", bool_or_none)
    if event and event.value == "mechanical_failure" and collision and collision.value is False:
        # The collision-estimate checks do not apply to the mechanical exclusion scenario.
        return FraudAnalysisResult(
            claim_id=data.claim_id, score=0, risk_level="low", review_threshold=_REVIEW_THRESHOLD,
        )
    if not event or event.value != "collision":
        return FraudAnalysisResult(
            claim_id=data.claim_id, score=None, risk_level="unknown",
            unavailable_checks=["collision_context"], review_threshold=_REVIEW_THRESHOLD,
        )

    estimate = estimate_evidence(data)
    accident_date = read_fact(data, "form", "incident_date", parse_date)
    estimate_date = read_fact(data, "pdf", "estimate_date", parse_date, evidence=estimate)
    declared = read_fact(data, "form", "estimated_amount_eur", parse_money)
    quoted = read_fact(data, "pdf", "amount_eur", parse_money, evidence=estimate)
    points = 0
    signals: list[FraudSignal] = []
    unavailable: list[str] = []

    if accident_date is None or estimate_date is None:
        unavailable.append("estimate_chronology")
    elif estimate_date.value < accident_date.value:
        days = (accident_date.value - estimate_date.value).days
        signals.append(FraudSignal(
            code="estimate_precedes_incident",
            explanation=f"Le devis précède de {days} jour(s) le sinistre déclaré.",
            evidence_ids=evidence_ids(accident_date, estimate_date),
        ))
        points += _DATE_POINTS

    if declared is None or quoted is None:
        unavailable.append("estimate_amount_comparison")
    else:
        difference = abs(declared.value - quoted.value)
        # The larger amount is the denominator so a declared zero remains evaluable.
        if difference > _AMOUNT_GAP * max(declared.value, quoted.value):
            signals.append(FraudSignal(
                code="material_amount_gap",
                explanation=f"Le montant déclaré et celui du devis diffèrent de {difference:.2f} EUR.",
                evidence_ids=evidence_ids(declared, quoted),
            ))
            points += _AMOUNT_POINTS

    score = min(points, 100) / 100
    if score >= _REVIEW_THRESHOLD:
        risk = "high"
    elif unavailable:
        risk = "unknown"
        score = None
    else:
        risk = "moderate" if signals else "low"
    return FraudAnalysisResult(
        claim_id=data.claim_id, score=score, risk_level=risk, signals=signals,
        unavailable_checks=unavailable, review_threshold=_REVIEW_THRESHOLD,
    )


def str_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def bool_or_none(value: object) -> bool | None:
    return value if isinstance(value, bool) else None
