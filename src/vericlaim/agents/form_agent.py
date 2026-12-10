"""Agent Formulaire (CODE pur) : transforme les champs du dossier en preuves."""
from __future__ import annotations

from ..interfaces import ClaimContext
from ..schemas import Evidence


def form_agent(ctx: ClaimContext) -> list[Evidence]:
    c = ctx.claim
    ref = f"claims.json[{c.claim_id}]"
    d = c.incident.date.isoformat()
    return [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref=f"{ref}#/incident/date",
            claim=f"La date du sinistre declaree est le {d}.",
            confidence=1.0,
            attributes={"incident_date": d},
        ),
        Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref=f"{ref}#/incident/type",
            claim=f"Le type de sinistre declare est : {c.incident.type}.",
            confidence=1.0,
            attributes={"incident_type": c.incident.type},
        ),
        Evidence(
            evidence_id="ev-form-incident-description",
            source_type="form",
            source_ref=f"{ref}#/incident/description",
            claim=f"Description declaree : {c.incident.description}",
            confidence=1.0,
            attributes={"description": c.incident.description},
        ),
        Evidence(
            evidence_id="ev-form-amount-declared",
            source_type="form",
            source_ref=f"{ref}#/estimated_amount_eur",
            claim=f"Le montant estime declare est de {c.estimated_amount_eur:g} EUR.",
            confidence=1.0,
            attributes={"declared_amount_eur": float(c.estimated_amount_eur)},
        ),
    ]