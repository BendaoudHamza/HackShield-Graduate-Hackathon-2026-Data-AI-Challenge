"""Consistency auditor: rule-based cross-source checks over the EvidenceStore only.

Checks (each issue string names the evidence ids involved):
- estimate relevance: when the estimate does not relate to the incident (e.g. a body-panel
  estimate for a mechanical failure) it is marked "not_applicable" and the date and amount
  comparisons are skipped. This is informational only, which is why CLM-SYN-004 stays
  consistent and low risk instead of showing a false amount contradiction;
- estimate dated before the incident (material);
- declared amount > 1.5 x estimate total (material);
- severity words ("major", "severe", "important", "total") vs at most one moderate damaged
  zone in the images (minor);
- collision declared but every image shows no damage (minor);
- declared_at more than 30 days after the incident (minor, format A only);
  declared_at before the incident (material).

Status: inconsistent if any material issue, ambiguous if only minor ones, else consistent.
"""

from vericlaim.evidence import validate_store
from vericlaim.facts import detect_findings, extract_facts
from vericlaim.models import Consistency, EvidenceStore

SEVERITY_BY_CODE = {
    "estimate_not_applicable": "info",
    "estimate_before_incident": "material",
    "amount_gap": "material",
    "declared_before_incident": "material",
    "severity_mismatch": "minor",
    "collision_no_visible_damage": "minor",
    "late_declaration": "minor",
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


def apply_consistency(store: EvidenceStore, consistency: Consistency | None = None) -> EvidenceStore:
    """Return a copy of the store with `consistency` written in, re-validated against the schema."""
    updated = store.model_copy(update={"consistency": consistency or audit(store)})
    validate_store(updated)
    return updated
