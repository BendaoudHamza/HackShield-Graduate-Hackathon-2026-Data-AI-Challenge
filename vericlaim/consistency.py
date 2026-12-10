"""Consistency auditor: rule-based cross-source checks over the EvidenceStore only.

Checks (each issue string names the evidence ids involved):
- estimate relevance: when the estimate does not relate to the incident (e.g. a body-panel
  estimate for a mechanical failure) it is marked "not_applicable" and the date and amount
  comparisons are skipped. This is informational only, which is why CLM-SYN-004 stays
  consistent and low risk instead of showing a false amount contradiction;
- estimate dated before the incident (material);
- declared amount > 1.5 x estimate total (material);
- several repair estimates whose amounts differ by more than 10% or whose dates differ (material);
- severity words ("major", "severe", "important", "total") vs at most one moderate damaged
  zone in the images (minor);
- collision declared but every image shows no damage (minor);
- declared_at more than 30 days after the incident (minor, format A only);
  declared_at before the incident (material);
- voice statement (audio agent) vs the form and photos: date, amount (more than 10% apart),
  incident type, severity words. Always minor: speech recognition can mishear, so a difference
  asks for a human check (C-04, the handler listens to the recording), never a fraud review, and
  none of these codes has a fraud weight. A statement too unclear to compare is "info" only.

Status: inconsistent if any material issue, ambiguous if only minor ones, else consistent.
"""

from vericlaim.facts import detect_findings, extract_facts
from vericlaim.models import Consistency, EvidenceStore

SEVERITY_BY_CODE = {
    "estimate_not_applicable": "info",
    "estimate_before_incident": "material",
    "amount_gap": "material",
    "estimates_disagree": "material",
    "declared_before_incident": "material",
    "severity_mismatch": "minor",
    "collision_no_visible_damage": "minor",
    "late_declaration": "minor",
    "audio_date_mismatch": "minor",
    "audio_amount_mismatch": "minor",
    "audio_type_mismatch": "minor",
    "audio_severity_mismatch": "minor",
    "audio_low_quality": "info",
    "audio_not_transcribed": "info",
    "audio_amount_unclear": "info",
    "audio_date_unclear": "info",
}


def audit(store: EvidenceStore) -> Consistency:
    """Return the consistency verdict for a store (does not modify it)."""
    issues: list[str] = []
    severities: list[str] = []
    for finding in detect_findings(extract_facts(store)):
        severity = SEVERITY_BY_CODE.get(finding.code)
        if severity is None:  # e.g. early_incident: a fraud signal, not a contradiction
            continue
        severities.append(severity)
        issues.append(
            f"[{severity}] {finding.code} ({', '.join(finding.evidence_ids)}): {finding.description}"
        )
    if "material" in severities:
        status = "inconsistent"
    elif "minor" in severities:
        status = "ambiguous"
    else:
        status = "consistent"
    return Consistency(status=status, issues=issues)
