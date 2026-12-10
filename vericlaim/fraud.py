"""Score observable review signals from a claim's evidence and assessments."""

from __future__ import annotations

from datetime import date, datetime

from vericlaim.consistency import (
    _ESTIMATE_AMOUNT,
    _ESTIMATE_DATE,
    _ESTIMATE_ZONES,
    _attribute,
    _date_value,
    _number_value,
    _usable,
    audit_consistency,
)
from vericlaim.contract.coverage import CLAUSE_EVIDENCE, DOCUMENT, EVIDENCE_ITEMS, assess_coverage
from vericlaim.models.decision import (
    ConsistencyResult, CoverageResult, FraudResult, FraudRisk, FraudSignal, IssueSeverity,
)
from vericlaim.models.evidence import EvidenceStatus, EvidenceStore, SourceType

THRESHOLD_MEDIUM = 0.30
THRESHOLD_HIGH = 0.60
WEIGHT_ESTIMATE_BEFORE_INCIDENT = 0.35
WEIGHT_AMOUNT_MISMATCH = 0.30
WEIGHT_DAMAGE_NOT_VISIBLE = 0.15
WEIGHT_RECENT_POLICY = 0.10
WEIGHT_LATE_DECLARATION = 0.10

_REQUIRED_FORM_IDS = {"ev-form-description"} | {f"ev-form-missing-{item.replace('_', '-')}" for item in EVIDENCE_ITEMS}


def _risk_band(score: float) -> FraudRisk:
    if score >= THRESHOLD_HIGH:
        return FraudRisk.HIGH
    if score >= THRESHOLD_MEDIUM:
        return FraudRisk.MEDIUM
    return FraudRisk.LOW


def _audit_signals(store: EvidenceStore, consistency: ConsistencyResult) -> list[FraudSignal]:
    # The paired evidence roles identify the audit rule without parsing its description.
    chronology = amount = damage = None
    for issue in consistency.issues:
        if issue.severity != IssueSeverity.MATERIAL or len(issue.evidence_ids) != 2:
            continue
        first, second = issue.evidence_ids
        primary, secondary = store.get(first), store.get(second)
        if not _usable(primary) or secondary is None or not _usable(secondary):
            continue
        if first == "ev-form-incident-date" and _ESTIMATE_DATE.fullmatch(second):
            if chronology is None:
                chronology = FraudSignal(
                    name="estimate_before_incident", weight=WEIGHT_ESTIMATE_BEFORE_INCIDENT,
                    description="Chronology signal: the repair estimate predates the incident.",
                    evidence_ids=issue.evidence_ids,
                )
        elif first == "ev-form-declared-amount" and _ESTIMATE_AMOUNT.fullmatch(second):
            if amount is None:
                amount = FraudSignal(
                    name="amount_mismatch", weight=WEIGHT_AMOUNT_MISMATCH,
                    description="Amount signal: the declared amount differs materially from the estimate.",
                    evidence_ids=issue.evidence_ids,
                )
        elif (first == "ev-form-description" or _ESTIMATE_ZONES.fullmatch(first)) and (
            secondary.source_type == SourceType.IMAGE
        ):
            if damage is None:
                damage = FraudSignal(
                    name="damage_not_visible", weight=WEIGHT_DAMAGE_NOT_VISIBLE,
                    description="Photo signal: the image conflicts with the stated location of damage.",
                    evidence_ids=issue.evidence_ids,
                )
    return [signal for signal in (chronology, amount, damage) if signal is not None]


def _declaration_date(store: EvidenceStore) -> date | None:
    value = _attribute(store.get("ev-form-declared-at"), "declared_at")
    try:
        return datetime.fromisoformat(value).date() if isinstance(value, str) else None
    except ValueError:
        return None


def _required_evidence_unavailable(store: EvidenceStore) -> bool:
    unusable = (EvidenceStatus.MISSING, EvidenceStatus.EXTRACTION_FAILED)
    if any(e.status in unusable and e.evidence_id in _REQUIRED_FORM_IDS for e in store.evidences):
        return True

    failed_document = any(DOCUMENT.fullmatch(e.evidence_id) and e.status == EvidenceStatus.EXTRACTION_FAILED
                          for e in store.evidences)
    amounts = [e for e in store.evidences if _ESTIMATE_AMOUNT.fullmatch(e.evidence_id)]
    dates = [e for e in store.evidences if _ESTIMATE_DATE.fullmatch(e.evidence_id)]
    if ((failed_document or any(e.status == EvidenceStatus.EXTRACTION_FAILED for e in amounts))
            and all(_number_value(e, "amount_eur") is None for e in amounts)):
        return True
    if ((failed_document or any(e.status == EvidenceStatus.EXTRACTION_FAILED for e in dates))
            and all(_date_value(e, "estimate_date") is None for e in dates)):
        return True

    images = store.by_source(SourceType.IMAGE)
    return (_attribute(store.get("ev-form-incident-type"), "incident_type") == "collision"
            and any(image.status == EvidenceStatus.EXTRACTION_FAILED for image in images)
            and not any(_usable(image) for image in images))


def score_fraud(
    store: EvidenceStore,
    consistency: ConsistencyResult | None = None,
    coverage: CoverageResult | None = None,
) -> FraudResult:
    """Score each observed signal once and apply the contract's triage rules."""
    if consistency is None:
        consistency = audit_consistency(store)
    if coverage is None:
        coverage = assess_coverage(store)
    if coverage.exclusion_applies:
        return FraudResult(score=0.0, risk=FraudRisk.LOW)

    signals = _audit_signals(store, consistency)
    incident_date = _date_value(store.get("ev-form-incident-date"), "incident_date")
    effective_from = _date_value(store.get("ev-policy-effective-from"), "effective_from")
    if incident_date is not None and effective_from is not None:
        policy_age = (incident_date - effective_from).days
        if 0 <= policy_age < 30:
            signals.append(FraudSignal(
                name="recent_policy", weight=WEIGHT_RECENT_POLICY,
                description=f"Policy timing signal: coverage started {policy_age} days before the incident.",
                evidence_ids=["ev-form-incident-date", "ev-policy-effective-from"],
            ))

    declared_date = _declaration_date(store)
    if incident_date is not None and declared_date is not None:
        delay = (declared_date - incident_date).days
        if delay > 30:
            signals.append(FraudSignal(
                name="late_declaration", weight=WEIGHT_LATE_DECLARATION,
                description=f"Declaration timing signal: the claim was declared {delay} days after the incident.",
                evidence_ids=["ev-form-incident-date", "ev-form-declared-at"],
            ))

    score = round(min(1.0, sum(signal.weight for signal in signals)), 4)
    evidence_gap = CLAUSE_EVIDENCE in coverage.applicable_clauses or _required_evidence_unavailable(store)
    risk = FraudRisk.UNKNOWN if evidence_gap else _risk_band(score)
    return FraudResult(score=score, risk=risk, signals=signals)


def apply_fraud(store: EvidenceStore, result: FraudResult) -> EvidenceStore:
    """Return a validated copy with the completed fraud assessment."""
    return EvidenceStore.model_validate({**store.model_dump(), "fraud": result.to_store()})


def replace_assessments(store: EvidenceStore, consistency: ConsistencyResult, fraud: FraudResult) -> EvidenceStore:
    """Return a validated copy with both completed assessments."""
    return EvidenceStore.model_validate({**store.model_dump(), "consistency": consistency.to_store(),
                                         "fraud": fraud.to_store()})
