"""Deterministic cross-modal consistency and explainable fraud risk evaluator."""

from __future__ import annotations

from datetime import date
from typing import Any

from backend.schemas import (
    ConsistencyCheck,
    ConsistencyStatus,
    EvidenceItem,
    FraudAssessment,
)
from backend.utils import (
    canonical_damage_zones,
    contains_keyword,
    is_finite_number,
    parse_iso_date,
)

FRAUD_REVIEW_THRESHOLD = 0.6

_SEVERE_DAMAGE_PHRASES: tuple[str, ...] = (
    "major damage",
    "severe damage",
    "total loss",
    "totaled",
    "write-off",
    "major collision",
    "severe collision",
    "major impact",
    "severe impact",
    "perte totale",
    "dommage majeur",
    "dommages majeurs",
    "degat majeur",
    "degats majeurs",
    "dégât majeur",
    "dégâts majeurs",
    "epave",
    "épave",
    "choc violent",
)

_INJECTION_SIGNAL = (
    "Prompt-injection pattern detected in claim narrative; "
    "content cannot steer adjudication (C-04)."
)


def _check_document_consistency(
    pdf_items: list[EvidenceItem],
    declared_amount: Any,
    incident_date: date | None,
) -> tuple[list[float], set[str], list[str], list[str], float, bool, bool]:
    """Validate repair estimate amounts, dates, and multi-estimate divergence."""
    estimate_amounts: list[float] = []
    pdf_zones: set[str] = set()
    issues: list[str] = []
    signals: list[str] = []
    delta_score = 0.0
    is_inconsistent = False
    is_ambiguous = False

    for pdf in pdf_items:
        amt = pdf.attributes.get("amount_eur")
        if is_finite_number(amt) and float(amt) > 0:
            estimate_amounts.append(float(amt))
            if is_finite_number(declared_amount):
                denom = max(float(declared_amount), float(amt), 1.0)
                ratio = abs(float(declared_amount) - float(amt)) / denom
                if ratio > 0.25:
                    signals.append(
                        f"Declared amount ({float(declared_amount):.0f} EUR) diverges from "
                        f"repair estimate ({float(amt):.0f} EUR) by {ratio * 100:.0f}% (risk indicator, C-04)."
                    )
                    issues.append(
                        f"Amount contradiction: declared {float(declared_amount):.0f} EUR "
                        f"vs estimate {float(amt):.0f} EUR."
                    )
                    delta_score += 0.35 if ratio > 0.5 else 0.25
                    is_inconsistent = True

        est_date = parse_iso_date(pdf.attributes.get("estimate_date"))
        if incident_date is not None and est_date is not None and est_date < incident_date:
            signals.append(
                f"Repair estimate date ({est_date.isoformat()}) precedes declared incident "
                f"date ({incident_date.isoformat()}) (risk indicator, C-04)."
            )
            issues.append(
                f"Timing contradiction: estimate dated {est_date.isoformat()} "
                f"before incident {incident_date.isoformat()}."
            )
            delta_score += 0.30
            is_inconsistent = True

        pdf_zones |= canonical_damage_zones(pdf.attributes.get("zone"))

    if pdf_items and not estimate_amounts:
        issues.append(
            "Repair estimate has no usable positive EUR amount; human review required (C-03)."
        )
        is_ambiguous = True
        delta_score += 0.10

    if len(estimate_amounts) >= 2:
        lowest, highest = min(estimate_amounts), max(estimate_amounts)
        if lowest > 0 and highest / lowest > 1.25:
            divergence = (highest - lowest) / highest
            signals.append(
                f"Submitted repair estimates disagree ({lowest:.0f} EUR vs "
                f"{highest:.0f} EUR, {divergence * 100:.0f}% spread) (risk indicator, C-04)."
            )
            issues.append(
                f"Estimate contradiction: {lowest:.0f} EUR vs {highest:.0f} EUR across submitted documents."
            )
            delta_score += 0.25
            is_inconsistent = True

    return (
        estimate_amounts,
        pdf_zones,
        issues,
        signals,
        delta_score,
        is_inconsistent,
        is_ambiguous,
    )


def _check_zone_consistency(
    form_zones: set[str],
    image_zones: set[str],
    pdf_zones: set[str],
) -> tuple[list[str], list[str], float, bool]:
    issues: list[str] = []
    signals: list[str] = []
    delta_score = 0.0
    is_inconsistent = False

    zone_pairs = (
        ("form", form_zones, "image", image_zones),
        ("form", form_zones, "repair_estimate", pdf_zones),
        ("image", image_zones, "repair_estimate", pdf_zones),
    )
    for name_a, zones_a, name_b, zones_b in zone_pairs:
        if zones_a and zones_b and not (zones_a & zones_b):
            signals.append(
                f"Damage zone mismatch between {name_a} and {name_b} (risk indicator, C-04)."
            )
            issues.append(f"Damage zone mismatch between {name_a} and {name_b}.")
            delta_score += 0.20
            is_inconsistent = True

    return issues, signals, delta_score, is_inconsistent


def _has_severity_discrepancy(
    damaged_images: list[EvidenceItem],
    description: str,
    declared_amount: Any,
    estimate_amounts: list[float],
) -> bool:
    if not damaged_images:
        return False
    if not all(
        str(img.attributes.get("severity", "")).lower() in ("minor", "moderate")
        for img in damaged_images
    ):
        return False
    claims_severe_text = contains_keyword(description, _SEVERE_DAMAGE_PHRASES)
    disproportionate_amount = (
        is_finite_number(declared_amount)
        and float(declared_amount) >= 5000
        and bool(estimate_amounts)
        and max(estimate_amounts) <= 2500
    )
    return claims_severe_text or disproportionate_amount


def evaluate_consistency_and_fraud(
    evidences: list[EvidenceItem],
) -> tuple[ConsistencyCheck, FraudAssessment]:
    """Evaluate cross-modal consistency and fraud risk solely from EvidenceItems."""
    form_items = [e for e in evidences if e.source_type == "form"]
    image_items = [e for e in evidences if e.source_type == "image"]
    pdf_items = [e for e in evidences if e.source_type == "pdf"]

    form_attrs = form_items[0].attributes if form_items else {}
    damage_type = str(form_attrs.get("damage_type", "")).lower()
    injection_detected = any(
        item.attributes.get("prompt_injection_detected") is True for item in form_items
    )

    if damage_type == "mechanical_failure":
        if injection_detected:
            return (
                ConsistencyCheck(
                    status="ambiguous",
                    issues=[
                        "Claim narrative contains instruction-injection patterns; "
                        "manual review is required (C-03/C-04)."
                    ],
                ),
                FraudAssessment(score=0.35, signals=[_INJECTION_SIGNAL]),
            )
        return (
            ConsistencyCheck(status="consistent", issues=[]),
            FraudAssessment(score=0.05, signals=[]),
        )

    issues: list[str] = []
    signals: list[str] = []
    score = 0.05
    is_inconsistent = False
    is_ambiguous = False

    if injection_detected:
        signals.append(_INJECTION_SIGNAL)
        issues.append(
            "Claim narrative contains instruction-injection patterns; "
            "manual review is required (C-03/C-04)."
        )
        score += 0.30
        is_ambiguous = True

    if not pdf_items:
        issues.append(
            "Missing required repair estimate or invoice for collision claim (C-03)."
        )
        is_ambiguous = True
        score += 0.05

    if not image_items:
        issues.append(
            "Missing required visual damage evidence for collision claim (C-03)."
        )
        is_ambiguous = True
        score += 0.05

    declared_amount = form_attrs.get("declared_amount")
    incident_date = parse_iso_date(form_attrs.get("incident_date"))
    form_zones = canonical_damage_zones(form_attrs.get("damage_zone"))
    description = str(form_attrs.get("description", "")).lower()

    (
        estimate_amounts,
        pdf_zones,
        doc_issues,
        doc_signals,
        doc_delta,
        doc_inconsistent,
        doc_ambiguous,
    ) = _check_document_consistency(pdf_items, declared_amount, incident_date)
    issues.extend(doc_issues)
    signals.extend(doc_signals)
    score += doc_delta
    is_inconsistent = is_inconsistent or doc_inconsistent
    is_ambiguous = is_ambiguous or doc_ambiguous

    damaged_images = [
        img
        for img in image_items
        if str(img.attributes.get("severity", "")).lower() != "none"
    ]
    image_zones: set[str] = set()
    for img in damaged_images:
        image_zones |= canonical_damage_zones(
            img.attributes.get("zone") or img.attributes.get("damage_zone")
        )

    zone_issues, zone_signals, zone_delta, zone_inconsistent = _check_zone_consistency(
        form_zones, image_zones, pdf_zones
    )
    issues.extend(zone_issues)
    signals.extend(zone_signals)
    score += zone_delta
    is_inconsistent = is_inconsistent or zone_inconsistent

    if image_items and not damaged_images:
        issues.append(
            "Submitted image shows no notable damage on the inspected zone; human review required (C-03)."
        )
        is_ambiguous = True

    if _has_severity_discrepancy(
        damaged_images, description, declared_amount, estimate_amounts
    ):
        signals.append(
            "Declared major damage/amount is disproportionate to moderate visual damage severity (risk indicator, C-04)."
        )
        issues.append("Severity discrepancy between declared claim and image assessment.")
        score += 0.12
        is_inconsistent = True

    status: ConsistencyStatus = (
        "inconsistent"
        if is_inconsistent
        else ("ambiguous" if is_ambiguous else "consistent")
    )
    clamped_score = round(min(max(score, 0.0), 1.0), 4)

    return (
        ConsistencyCheck(status=status, issues=list(dict.fromkeys(issues))),
        FraudAssessment(score=clamped_score, signals=list(dict.fromkeys(signals))),
    )
