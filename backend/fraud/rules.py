from __future__ import annotations

from datetime import date
from decimal import Decimal

from backend.evidence.models import FraudSignal
from backend.evidence.models import EvidenceStore


ABSOLUTE_MISMATCH_EUR = Decimal("1000")
RELATIVE_MISMATCH_MIN_EUR = Decimal("500")
RELATIVE_MISMATCH_RATIO = Decimal("0.20")


def evaluate_fraud(incident_date: date, declared_amount: float | Decimal, estimate_date: date | None, estimate_amount: float | Decimal | None, excluded_peril: bool = False) -> list[FraudSignal]:
    """Return explainable contradiction signals, independently of coverage.

    ``excluded_peril`` is retained for API compatibility but deliberately does
    not suppress evidence-integrity signals.
    """
    signals: list[FraudSignal] = []
    if estimate_date is not None and estimate_date < incident_date:
        signals.append(FraudSignal(signal_id="fraud-estimate-before-incident", code="estimate_before_incident", risk_level="high", contribution=0.5, evidence_ids=["ev-form-incident-date", "ev-pdf-estimate-date"], explanation="Le devis de réparation est antérieur à la date déclarée du sinistre."))
    if estimate_amount is not None:
        declared = Decimal(str(declared_amount))
        estimate = Decimal(str(estimate_amount))
        difference = abs(declared - estimate)
        ratio = difference / estimate if estimate > 0 else Decimal("1")
        material = difference >= ABSOLUTE_MISMATCH_EUR or (
            difference >= RELATIVE_MISMATCH_MIN_EUR and ratio >= RELATIVE_MISMATCH_RATIO
        )
        if material:
            risk = "high" if difference >= ABSOLUTE_MISMATCH_EUR else "medium"
            contribution = 0.5 if difference >= Decimal("2000") else (0.4 if risk == "high" else 0.3)
            signals.append(FraudSignal(signal_id="fraud-material-amount-mismatch", code="material_amount_mismatch", risk_level=risk, contribution=contribution, evidence_ids=["ev-form-declared-amount", "ev-pdf-estimate-amount"], explanation=f"Le montant déclaré et le devis diffèrent de {difference:.2f} EUR ({ratio:.1%})."))
    return signals


def signals_from_evidence_store(store: EvidenceStore) -> list[FraudSignal]:
    attributes = {item.evidence_id: item.attributes for item in store.evidences}
    incident = attributes.get("ev-form-incident-date", {}).get("incident_date")
    declared = attributes.get("ev-form-declared-amount", {}).get("amount_eur")
    estimate_date = attributes.get("ev-pdf-estimate-date", {}).get("estimate_date")
    estimate_amount = attributes.get("ev-pdf-estimate-amount", {}).get("amount_eur")
    if not isinstance(incident, str) or not isinstance(declared, (int, float)):
        return []
    evaluated = evaluate_fraud(
        date.fromisoformat(incident),
        Decimal(str(declared)),
        date.fromisoformat(estimate_date) if isinstance(estimate_date, str) else None,
        Decimal(str(estimate_amount)) if isinstance(estimate_amount, (int, float)) else None,
    )
    allowed_codes = set(store.fraud.signals)
    return [item for item in evaluated if item.code in allowed_codes]


__all__ = ["evaluate_fraud", "signals_from_evidence_store"]
