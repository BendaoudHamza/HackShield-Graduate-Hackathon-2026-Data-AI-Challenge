"""Cross-modal Consistency Auditor operating strictly over EvidenceStore."""

from __future__ import annotations

from datetime import date

from vericlaim.schemas import ConsistencySummary, ErrorState, EvidenceStore


def _parse_iso(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val[:10])
    except ValueError:
        return None


def audit_consistency(
    store: EvidenceStore,
    error_states: list[ErrorState],
) -> ConsistencySummary:
    """Audit completeness, temporal alignment, amounts, and modality agreement inside EvidenceStore."""
    issues: list[str] = []
    has_inconsistency = False
    has_ambiguity = False

    inc_date: date | None = None
    inc_type = ""
    declared_amt: float | None = None
    est_amt: float | None = None
    est_date: date | None = None
    within_effective = True
    has_prompt_injection = False

    image_items = store.find_by_type("image")

    for ev in store.evidences:
        if ev.source_type == "form":
            if "incident_date" in ev.attributes:
                inc_date = _parse_iso(str(ev.attributes["incident_date"]))
            if "incident_type" in ev.attributes:
                inc_type = str(ev.attributes["incident_type"]).lower()
            if "declared_amount_eur" in ev.attributes:
                declared_amt = float(ev.attributes["declared_amount_eur"])
        elif ev.source_type == "pdf":
            if ev.attributes.get("prompt_injection_detected"):
                has_prompt_injection = True
            if "amount_eur" in ev.attributes:
                est_amt = float(ev.attributes["amount_eur"])
            if "estimate_date" in ev.attributes:
                est_date = _parse_iso(str(ev.attributes["estimate_date"]))
        elif ev.source_type == "contract":
            if "within_effective_dates" in ev.attributes:
                within_effective = bool(ev.attributes["within_effective_dates"])

    if ErrorState.EXTRACTION_FAILED in error_states or ErrorState.LOW_QUALITY in error_states:
        has_ambiguity = True
        issues.append("One or more attachments failed extraction or failed image/document quality checks.")

    if "mechanical" in inc_type:
        if has_prompt_injection:
            return ConsistencySummary(
                status="inconsistent",
                issues=["Security contradiction: prompt-injection payload detected in document."],
            )
        return ConsistencySummary(
            status="consistent",
            issues=["Incident declared as mechanical_failure (evaluated directly against Clause C-02 exclusion)."],
        )

    if not within_effective:
        issues.append("Incident date falls outside policy effective dates.")

    if inc_date and est_date and est_date < inc_date:
        has_inconsistency = True
        issues.append(
            f"Temporal contradiction: repair estimate ({est_date.isoformat()}) predates incident ({inc_date.isoformat()})."
        )

    if declared_amt is not None and est_amt is not None and est_amt > 0:
        ratio = declared_amt / est_amt
        if ratio >= 1.5 or ratio <= 0.5:
            has_inconsistency = True
            issues.append(
                f"Financial contradiction: declared amount ({declared_amt:.0f} EUR) diverges from repair estimate ({est_amt:.0f} EUR, ratio={ratio:.2f}x)."
            )

    if has_prompt_injection:
        has_inconsistency = True
        issues.append("Security contradiction: prompt-injection payload detected in document.")

    if "collision" in inc_type:
        if est_amt is None:
            has_ambiguity = True
            issues.append("Missing repair estimate document for declared collision claim.")
        if not image_items:
            has_ambiguity = True
            issues.append("Missing damage photograph for declared collision claim.")
        else:
            damaged = [im for im in image_items if im.attributes.get("severity") not in {"none", "unknown", None}]
            if not damaged:
                has_ambiguity = True
                issues.append("Provided image(s) show no visible damage or low quality for declared collision.")

    if has_inconsistency:
        status = "inconsistent"
    elif has_ambiguity:
        status = "ambiguous"
    else:
        status = "consistent"

    return ConsistencySummary(status=status, issues=issues)
