"""Agent formulaire : transforme la declaration en preuves structurees (source_type=form)."""

from __future__ import annotations

from ..models import Claim, Evidence, PipelineIssue
from ..text_utils import extract_zones, text_severity


def run(claim: Claim) -> tuple[list[Evidence], list[PipelineIssue]]:
    src = claim.source_path
    ev: list[Evidence] = []

    if claim.incident_date:
        ev.append(Evidence(
            evidence_id="ev-form-incident-date", source_type="form",
            source_ref=f"{src}#/incident/date",
            claim=f"La date du sinistre declaree est le {claim.incident_date}.",
            confidence=1.0, attributes={"kind": "incident_date", "incident_date": claim.incident_date},
        ))

    if claim.incident_type:
        inferred = claim.incident_type_inferred
        ev.append(Evidence(
            evidence_id="ev-form-incident-type", source_type="form",
            source_ref=f"{src}#/incident/{'description' if inferred else 'type'}",
            claim=(f"Le type d'incident est '{claim.incident_type}'"
                   + (" (deduit de la description)." if inferred else " (declare).")),
            confidence=0.75 if inferred else 1.0,
            attributes={"kind": "incident_type", "incident_type": claim.incident_type, "inferred": inferred},
        ))

    if claim.description.strip():
        zones = sorted(extract_zones(claim.description))
        ev.append(Evidence(
            evidence_id="ev-form-description", source_type="form",
            source_ref=f"{src}#/incident/description",
            claim=f"Description declaree : \"{claim.description}\"",
            confidence=1.0,
            attributes={"kind": "description", "text": claim.description, "zones": zones,
                        "severity": text_severity(claim.description)},
        ))

    if claim.estimated_amount_eur is not None:
        ev.append(Evidence(
            evidence_id="ev-form-declared-amount", source_type="form",
            source_ref=f"{src}#/estimated_amount_eur",
            claim=f"Le montant estime declare est de {claim.estimated_amount_eur:g} EUR.",
            confidence=1.0,
            attributes={"kind": "declared_amount", "amount_eur": claim.estimated_amount_eur},
        ))

    if claim.declared_at:
        ev.append(Evidence(
            evidence_id="ev-form-declared-at", source_type="form",
            source_ref=f"{src}#/declared_at",
            claim=f"Le sinistre a ete declare le {claim.declared_at[:10]}.",
            confidence=1.0, attributes={"kind": "declaration_date", "declared_at": claim.declared_at},
        ))

    return ev, []
