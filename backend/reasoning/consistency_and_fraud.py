"""Deterministic cross-modal consistency and explainable fraud risk evaluator."""

from __future__ import annotations

from backend.schemas import ConsistencyCheck, ConsistencyStatus, EvidenceItem, FraudAssessment
from backend.utils import canonical_damage_zones, is_finite_number, parse_iso_date

FRAUD_REVIEW_THRESHOLD = 0.6


def evaluate_consistency_and_fraud(
    evidences: list[EvidenceItem],
) -> tuple[ConsistencyCheck, FraudAssessment]:
    """Evaluate cross-modal consistency and fraud risk solely from EvidenceItems."""
    form_items = [e for e in evidences if e.source_type == "form"]
    image_items = [e for e in evidences if e.source_type == "image"]
    pdf_items = [e for e in evidences if e.source_type == "pdf"]

    form_attrs = form_items[0].attributes if form_items else {}
    damage_type = str(form_attrs.get("damage_type", "")).lower()

    if damage_type == "mechanical_failure":
        return (
            ConsistencyCheck(status="consistent", issues=[]),
            FraudAssessment(score=0.05, signals=[]),
        )

    issues: list[str] = []
    signals: list[str] = []
    score = 0.05
    is_inconsistent = False
    is_ambiguous = False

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

    estimate_amounts: list[float] = []
    pdf_zones: set[str] = set()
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
                        f"Amount contradiction: declared {float(declared_amount):.0f} EUR vs estimate {float(amt):.0f} EUR."
                    )
                    score += 0.35 if ratio > 0.5 else 0.25
                    is_inconsistent = True

        est_date = parse_iso_date(pdf.attributes.get("estimate_date"))
        if incident_date is not None and est_date is not None and est_date < incident_date:
            signals.append(
                f"Repair estimate date ({est_date.isoformat()}) precedes declared incident "
                f"date ({incident_date.isoformat()}) (risk indicator, C-04)."
            )
            issues.append(
                f"Timing contradiction: estimate dated {est_date.isoformat()} before incident {incident_date.isoformat()}."
            )
            score += 0.30
            is_inconsistent = True

        pdf_zones |= canonical_damage_zones(pdf.attributes.get("zone"))

    damaged_images = [
        img for img in image_items if str(img.attributes.get("severity", "")).lower() != "none"
    ]
    image_zones: set[str] = set()
    for img in damaged_images:
        image_zones |= canonical_damage_zones(
            img.attributes.get("zone") or img.attributes.get("damage_zone")
        )

    zone_pairs = [
        ("form", form_zones, "image", image_zones),
        ("form", form_zones, "repair_estimate", pdf_zones),
        ("image", image_zones, "repair_estimate", pdf_zones),
    ]
    for name_a, zones_a, name_b, zones_b in zone_pairs:
        if zones_a and zones_b and not (zones_a & zones_b):
            signals.append(
                f"Damage zone mismatch between {name_a} and {name_b} (risk indicator, C-04)."
            )
            issues.append(f"Damage zone mismatch between {name_a} and {name_b}.")
            score += 0.20
            is_inconsistent = True

    if image_items and not damaged_images:
        issues.append(
            "Submitted image shows no notable damage on the inspected zone; human review required (C-03)."
        )
        is_ambiguous = True

    if (
        damaged_images
        and all(
            str(img.attributes.get("severity", "")).lower() in ("minor", "moderate")
            for img in damaged_images
        )
        and (
            any(word in description for word in ("major", "severe", "total", "majeur"))
            or (
                is_finite_number(declared_amount)
                and float(declared_amount) >= 5000
                and estimate_amounts
                and max(estimate_amounts) <= 2500
            )
        )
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
