"""Deterministic cross-modal coherence checks."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from backend.evidence.models import ConsistencyAssessment, ConsistencyStatus


def audit_claim_coherence(
    incident_date: date,
    declared_amount: Decimal,
    estimate_date: date | None,
    estimate_amount: Decimal | None,
) -> ConsistencyAssessment:
    issues: list[str] = []
    inconsistent = False
    if estimate_date is None or estimate_amount is None:
        return ConsistencyAssessment(
            status=ConsistencyStatus.AMBIGUOUS,
            issues=["Un devis de réparation vérifié est manquant."],
        )
    if estimate_date < incident_date:
        issues.append("Le devis de réparation est antérieur à la date déclarée du sinistre.")
        inconsistent = True
    difference = abs(declared_amount - estimate_amount)
    ratio = difference / estimate_amount if estimate_amount > 0 else Decimal("1")
    if difference >= Decimal("500") and ratio >= Decimal("0.20"):
        issues.append(f"Le montant déclaré et le devis diffèrent de {difference:.2f} EUR ({ratio:.1%}).")
        inconsistent = True
    elif difference > 0:
        issues.append(f"Le montant déclaré et le devis diffèrent de {difference:.2f} EUR.")
    status = ConsistencyStatus.INCONSISTENT if inconsistent else (ConsistencyStatus.AMBIGUOUS if issues else ConsistencyStatus.CONSISTENT)
    return ConsistencyAssessment(status=status, issues=issues)


__all__ = ["audit_claim_coherence"]
