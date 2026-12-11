"""The consistency auditor: facts that contradict each other across the sources of one claim (clause C-04: "material
contradictions between the declared date, the damage description, the repair estimate and available history").

Version 1 compares dates and plates. Damage zones ("right fender", "aile avant gauche", "the front bumper") need one
vocabulary first, so "ambiguous" is not produced yet.
"""

from __future__ import annotations

from vericlaim.evidence import Evidence
from vericlaim.models import Consistency


def _plate(value: str) -> str:
    return "".join(ch for ch in value.upper() if ch.isalnum())


def audit_consistency(evidences: list[Evidence]) -> Consistency:
    """Compare the declared incident date with the dates the documents give, and the insured vehicle's plates."""
    by_id = {e.evidence_id: e for e in evidences}
    issues: list[tuple[str, list[str]]] = []

    declared = by_id.get("ev-form-incident-date")
    if declared:
        for e in evidences:
            stated = e.attributes.get("incident_date") if e.source_type == "pdf" else None
            if stated and stated != declared.attributes["date"]:
                issues.append((f"incident_date_mismatch: the {e.attributes.get('document_type', 'document')} gives "
                               f"{stated} as the date of the accident, the customer declared "
                               f"{declared.attributes['date']}", [e.evidence_id, declared.evidence_id]))

    plates = {e.evidence_id: _plate(e.attributes["plate"]) for e in evidences
              if e.source_type == "pdf" and e.evidence_id.endswith("-vehicle") and e.attributes.get("plate")}
    if len(set(plates.values())) > 1:
        issues.append(("vehicle_plate_mismatch: the documents name different plates for the insured vehicle: "
                       + ", ".join(sorted(set(plates.values()))), list(plates)))

    return Consistency(status="inconsistent" if issues else "consistent",
                       issues=[f"{text} ({', '.join(ids)})" for text, ids in issues],
                       evidence_ids=list(dict.fromkeys(i for _, ids in issues for i in ids)))
