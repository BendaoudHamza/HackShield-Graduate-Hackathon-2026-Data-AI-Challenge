"""Tache 2 - Agent formulaire (modalite "donnees declarees" + police).

Transforme la declaration et la police en preuves numerotees. Ces preuves
disent ce qui est DECLARE ou ECRIT dans la police, pas ce qui est vrai :
c'est le croisement avec les images et le devis qui revelera les contradictions.
"""
from __future__ import annotations

import re

from vericlaim.agents.intake import IntakeResult
from vericlaim.schemas import Evidence
from vericlaim.utils import parse_date

# Indices lexicaux simples sur la description (FR + EN), documentes et testables
SEVERITY_WORDS = {
    "major": ["major", "majeur", "majeurs", "important", "importants", "severe", "grave", "total"],
    "minor": ["low speed", "faible vitesse", "leger", "legere", "minor", "rayure", "parking", "stationnement"],
}
ZONE_WORDS = {
    "lateral": ["lateral", "laterale", "side", "portiere", "door", "flanc"],
    "front": ["front", "avant", "pare-chocs avant", "bumper"],
    "rear": ["rear", "arriere", "back"],
}
CIRCUMSTANCE_WORDS = {
    "overnight": ["overnight", "nuit", "nocturne"],
    "alleged": ["alleged", "pretendu", "suppose"],
    "no_collision": ["without a collision", "sans collision", "sans choc"],
}


def _find(text: str, table: dict[str, list[str]]) -> list[str]:
    t = text.lower()
    return [k for k, words in table.items() if any(re.search(rf"\b{re.escape(w)}\b", t) for w in words)]


def analyze_form(intake: IntakeResult) -> list[Evidence]:
    claim, policy = intake.claim, intake.policy
    ref = f"claims.json#{claim.claim_id}"
    desc = claim.incident.description
    severity = _find(desc, SEVERITY_WORDS)
    zones = _find(desc, ZONE_WORDS)
    circumstances = _find(desc, CIRCUMSTANCE_WORDS)
    incident = parse_date(claim.incident.date)
    start, end = parse_date(policy.effective_from), parse_date(policy.effective_to)
    if start and end:
        in_period = start <= incident <= end
        policy_age_days = (incident - start).days
        period_claim = (f"La police est valable du {start} au {end} ; le sinistre du {incident} "
                        + ("est dans la periode." if in_period else "est HORS periode."))
        period_conf = 1.0
    else:   # dates de police non fournies : on ne conclut pas
        in_period, policy_age_days = None, None
        period_claim = "Les dates de validite de la police ne sont pas fournies : periode non verifiable."
        period_conf = 0.5
    type_claim = (f"Le type de sinistre deduit de la description est : {claim.incident.type}."
                  if claim.incident.type_inferred else f"Le type de sinistre declare est : {claim.incident.type}.")

    images = [a for a in intake.attachments if a.modality == "image" and a.exists]
    documents = [a for a in intake.attachments if a.modality == "document" and a.exists]
    pref = (f"claim.json#/policy/{policy.policy_id}" if claim.incident.type_inferred
            else f"policies.json#{policy.policy_id}")

    return [
        Evidence(evidence_id="ev-form-incident-date", source_type="form", source_ref=f"{ref}/incident/date",
                 claim=f"La date du sinistre declaree est le {incident.isoformat()}.", confidence=1.0,
                 attributes={"incident_date": incident.isoformat()}),
        Evidence(evidence_id="ev-form-incident-type", source_type="form", source_ref=f"{ref}/incident/type",
                 claim=type_claim, confidence=0.8 if claim.incident.type_inferred else 1.0,
                 attributes={"incident_type": claim.incident.type, "inferred": claim.incident.type_inferred}),
        Evidence(evidence_id="ev-form-description", source_type="form", source_ref=f"{ref}/incident/description",
                 claim=f"Description declaree : \"{desc}\"", confidence=1.0,
                 attributes={"description": desc, "declared_severity": severity[0] if severity else None,
                             "declared_zones": zones, "circumstances": circumstances}),
        Evidence(evidence_id="ev-form-declared-amount", source_type="form", source_ref=f"{ref}/estimated_amount_eur",
                 claim=f"Le montant declare par l'assure est de {claim.estimated_amount_eur:.0f} EUR.", confidence=1.0,
                 attributes={"amount_eur": claim.estimated_amount_eur}),
        Evidence(evidence_id="ev-form-attachments", source_type="form", source_ref=f"{ref}/attachments",
                 claim=(f"Le dossier contient {len(images)} image(s) et {len(documents)} document(s) lisibles"
                        + (f" ; pieces manquantes ou non supportees : {len(intake.issues)}." if intake.issues else ".")),
                 confidence=1.0,
                 attributes={"n_images": len(images), "n_documents": len(documents),
                             "has_repair_estimate": bool(documents), "issues": intake.issues}),
        Evidence(evidence_id="ev-policy-coverage", source_type="contract", source_ref=f"{pref}/coverage",
                 claim=f"La police {policy.policy_id} ({policy.product}) couvre : {', '.join(policy.coverage)}.",
                 confidence=1.0, attributes={"coverage": policy.coverage, "product": policy.product}),
        Evidence(evidence_id="ev-policy-deductible", source_type="contract", source_ref=f"{pref}/deductible_eur",
                 claim=f"La franchise prevue par la police est de {policy.deductible_eur:.0f} EUR.", confidence=1.0,
                 attributes={"deductible_eur": policy.deductible_eur}),
        Evidence(evidence_id="ev-policy-period", source_type="contract", source_ref=f"{pref}/effective",
                 claim=period_claim, confidence=period_conf,
                 attributes={"effective_from": start.isoformat() if start else None,
                             "effective_to": end.isoformat() if end else None,
                             "incident_in_period": in_period, "policy_age_days": policy_age_days}),
    ]
