"""Explainable cross-modal Fraud & Consistency Scorer operating purely on EvidenceStore items."""

from __future__ import annotations

from datetime import date
from typing import Any

from vericlaim.models.schemas import (
    ConsistencySummary,
    ErrorCode,
    EvidenceItem,
    FraudSummary,
)


def _find_first(evidences: list[EvidenceItem], ev_id_prefix: str) -> EvidenceItem | None:
    for ev in evidences:
        if ev.evidence_id.startswith(ev_id_prefix):
            return ev
    return None


def evaluate_fraud_and_consistency(
    evidences: list[EvidenceItem],
    error_states: list[ErrorCode],
) -> tuple[FraudSummary, ConsistencySummary, dict[str, Any]]:
    """Compute calibrated fraud score [0, 1], explainable signals, and cross-modal consistency.

    Crucial Actuarial Rule (Clauses C-02, C-03, C-04):
    - Openly declared excluded perils (e.g., mechanical_failure without collision) are coverage
      exclusions (C-02), not collision fraud.
    - Missing documents alone (C-03) create ambiguity (`ambiguous` -> `human_review`) without
      falsely accusing the policyholder of fraud.
    - Material contradictions across modalities (pre-dated repair invoice, large amount inflation,
      mismatched damage zone, adversarial prompt injection) elevate fraud risk (`inconsistent` -> `fraud_review`, C-04).
    """
    signals: list[str] = []
    issues: list[str] = []
    risk_points = 0.08  # Baseline nominal auto claim risk

    date_ev = _find_first(evidences, "ev-form-incident-date")
    details_ev = _find_first(evidences, "ev-form-incident-details")
    policy_ev = _find_first(evidences, "ev-form-policy-coverage")
    inv_ev = _find_first(evidences, "ev-form-attachments-inventory")

    image_evs = [ev for ev in evidences if ev.source_type == "image"]
    pdf_evs = [ev for ev in evidences if ev.source_type == "pdf"]
    audio_evs = [ev for ev in evidences if ev.source_type == "audio"]

    incident_type = str((details_ev.attributes if details_ev else {}).get("incident_type") or "collision")
    declared_zone = str((details_ev.attributes if details_ev else {}).get("declared_zone") or "unspecified")
    declared_amount = float((details_ev.attributes if details_ev else {}).get("estimated_amount_eur") or 0.0)
    description = str((details_ev.attributes if details_ev else {}).get("description") or "").lower()

    policy_attrs = policy_ev.attributes if policy_ev else {}
    coverages: list[str] = list(policy_attrs.get("coverage") or [])
    within_dates = bool(policy_attrs.get("within_effective_dates", True))
    days_since_inception = policy_attrs.get("days_since_inception")

    inv_attrs = inv_ev.attributes if inv_ev else {}
    missing_files: list[str] = list(inv_attrs.get("missing_files") or [])
    has_image = bool(inv_attrs.get("has_damage_image", False))
    has_doc = bool(inv_attrs.get("has_repair_document", False))

    # Determine if peril is upfront contractually excluded (e.g., mechanical failure or no matching coverage)
    is_mechanical_exclusion = incident_type in {"mechanical_failure", "wear_and_tear", "breakdown"}
    is_glass_claim = declared_zone == "glass" or any(
        ev.attributes.get("vehide_class") == "vo_kinh" for ev in image_evs
    )
    has_applicable_coverage = (
        ("glass" in coverages or "collision_damage" in coverages)
        if is_glass_claim
        else ("collision_damage" in coverages)
    )
    is_upfront_excluded = is_mechanical_exclusion or (not has_applicable_coverage) or (not within_dates)

    # 1. Check prompt-injection / document tampering across all PDFs
    for pev in pdf_evs:
        if pev.attributes.get("prompt_injection_detected"):
            risk_points += 0.65
            msg = (
                f"[{pev.evidence_id}] Adversarial prompt-injection or tampering instructions "
                f"detected inside '{pev.attributes.get('file_name')}'."
            )
            signals.append(msg)
            issues.append(msg)

    # 2. Check missing / corrupted evidence (Clause C-03)
    if missing_files:
        issues.append(
            f"[ev-form-attachments-inventory] Referenced attachment file(s) missing on disk: {missing_files}."
        )
    if ErrorCode.LOW_QUALITY in error_states or ErrorCode.EXTRACTION_FAILED in error_states:
        issues.append("One or more attachments failed quality or extraction checks (unreadable/corrupted).")

    if not is_upfront_excluded:
        if not has_doc or not pdf_evs:
            issues.append(
                "[ev-form-attachments-inventory] Missing repair estimate document required to verify repair cost."
            )
        if not has_image or not image_evs:
            issues.append(
                "[ev-form-attachments-inventory] Missing vehicle damage photograph/diagram to corroborate physical impact."
            )

    # 3. Visual damage corroboration checks
    damaged_images = [ev for ev in image_evs if ev.attributes.get("damage_detected") is True]
    readable_images = [
        ev
        for ev in image_evs
        if not ev.attributes.get("unreadable") and not ev.attributes.get("low_quality")
    ]

    if not is_upfront_excluded and readable_images and not damaged_images:
        issues.append(
            f"[{readable_images[0].evidence_id}] Submitted vehicle image(s) show no notable physical damage "
            f"despite a declared {declared_amount:.0f} EUR {incident_type} claim."
        )
        if has_doc and declared_amount >= 1500:
            risk_points += 0.30
            signals.append(
                f"[{readable_images[0].evidence_id}] Visual inspection shows undamaged vehicle despite submitted repair claim."
            )

    # Check zone mismatch when both declared zone and damaged image zone are specific lateral/axial sides
    specific_zones = {"front", "rear", "left_side", "right_side"}
    if not is_upfront_excluded and declared_zone in specific_zones and damaged_images:
        img_zones = {str(ev.attributes.get("zone") or "") for ev in damaged_images}
        specific_img_zones = img_zones & specific_zones
        if specific_img_zones and declared_zone not in specific_img_zones:
            risk_points += 0.32
            msg = (
                f"[{damaged_images[0].evidence_id}, ev-form-incident-details] Declared impact zone "
                f"'{declared_zone}' contradicts damaged zone(s) {sorted(specific_img_zones)} visible in image evidence."
            )
            signals.append(msg)
            issues.append(msg)

    # 4. Cross-modal Temporal & Financial checks against Repair Estimate (when peril is insured)
    valid_pdfs = [
        ev for ev in pdf_evs if ev.attributes.get("amount_eur") is not None
    ]
    if not is_upfront_excluded and valid_pdfs:
        pev = valid_pdfs[0]
        est_amount = float(pev.attributes["amount_eur"])
        est_date_str = pev.attributes.get("estimate_date")
        inc_date_str = (date_ev.attributes if date_ev else {}).get("incident_date")

        # 4a. Temporal paradox: repair estimate dated BEFORE incident date
        if est_date_str and inc_date_str:
            try:
                est_dt = date.fromisoformat(str(est_date_str)[:10])
                inc_dt = date.fromisoformat(str(inc_date_str)[:10])
                if est_dt < inc_dt:
                    days_before = (inc_dt - est_dt).days
                    risk_points += 0.48
                    msg = (
                        f"[{pev.evidence_id}, ev-form-incident-date] Temporal contradiction: "
                        f"repair estimate is dated {est_date_str} ({days_before} days BEFORE declared incident date {inc_date_str})."
                    )
                    signals.append(msg)
                    issues.append(msg)
            except ValueError:
                pass

        # 4b. Financial inflation: declared claim amount dramatically exceeds repair estimate
        if declared_amount > 0 and est_amount > 0:
            ratio = declared_amount / est_amount
            diff = abs(declared_amount - est_amount)
            if ratio >= 1.50 and diff >= 500:
                risk_points += 0.34
                msg = (
                    f"[ev-form-incident-details, {pev.evidence_id}] Material amount discrepancy: "
                    f"claimed {declared_amount:.0f} EUR vs documented repair estimate of {est_amount:.0f} EUR ({ratio:.1f}x)."
                )
                signals.append(msg)
                issues.append(msg)
            elif ratio <= 0.50 and diff >= 500:
                risk_points += 0.20
                msg = (
                    f"[ev-form-incident-details, {pev.evidence_id}] Repair estimate ({est_amount:.0f} EUR) "
                    f"is more than double initial declared estimate ({declared_amount:.0f} EUR)."
                )
                signals.append(msg)
                issues.append(msg)

    # 5. Contextual behavioral weak signals (overnight high-amount + moderate damage / recent policy)
    if not is_upfront_excluded:
        if "overnight" in description and declared_amount >= 6000:
            max_sev = {str(ev.attributes.get("severity")) for ev in damaged_images}
            if max_sev and "severe" not in max_sev:
                risk_points += 0.12
                signals.append(
                    "[ev-form-incident-details] High-value alleged overnight loss exceeds observed moderate panel severity."
                )
        if isinstance(days_since_inception, int) and 0 <= days_since_inception <= 14 and declared_amount >= 3000:
            risk_points += 0.15
            signals.append(
                f"[ev-form-policy-coverage] High-value claim filed {days_since_inception} days after policy inception."
            )

    # 6. Audio vs Form consistency check (if audio modality supplied)
    for aev in audio_evs:
        azone = aev.attributes.get("zone")
        if azone in specific_zones and declared_zone in specific_zones and azone != declared_zone:
            risk_points += 0.25
            msg = f"[{aev.evidence_id}, ev-form-incident-details] Audio statement zone '{azone}' contradicts form zone '{declared_zone}'."
            signals.append(msg)
            issues.append(msg)

    # Finalize score and consistency status
    if not signals and not issues:
        score = round(min(risk_points, 0.12), 2)
        status = "consistent"
    elif signals and risk_points >= 0.50:
        score = round(min(risk_points, 0.96), 2)
        status = "inconsistent"
    elif issues:
        # Ambiguous / missing evidence without strong fraud signals (e.g., CLM-SYN-002)
        score = round(min(max(risk_points, 0.18), 0.35), 2)
        status = "ambiguous"
    else:
        score = round(min(risk_points, 0.45), 2)
        status = "consistent"

    diagnostics = {
        "is_mechanical_exclusion": is_mechanical_exclusion,
        "is_upfront_excluded": is_upfront_excluded,
        "has_applicable_coverage": has_applicable_coverage,
        "within_effective_dates": within_dates,
        "has_valid_estimate": bool(valid_pdfs),
        "has_damaged_image": bool(damaged_images),
        "verified_estimate_amount_eur": float(valid_pdfs[0].attributes["amount_eur"]) if valid_pdfs else None,
        "deductible_eur": float(policy_attrs.get("deductible_eur") or 0.0),
    }

    return (
        FraudSummary(score=score, signals=signals),
        ConsistencySummary(status=status, issues=issues),  # type: ignore[arg-type]
        diagnostics,
    )
