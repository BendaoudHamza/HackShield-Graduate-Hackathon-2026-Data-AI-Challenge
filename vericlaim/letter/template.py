"""Draft decision letter for the claimant (French, D-13), built from the validated Decision and its store only.

Template-based: every sentence is either fixed wording or a value already carried by the validated decision
(explanation, amounts, cited clauses and evidence), so the letter adds no new claim. A fraud review is announced
as a routine check, never as an accusation (C-04). The letter is a draft for a claims handler to approve.
"""

from __future__ import annotations

from vericlaim.models import Decision, EvidenceStore

HEADLINE = {
    "covered": "Sinistre couvert",
    "not_covered": "Sinistre non couvert",
    "undetermined": "Dossier en cours d'examen",
}
NEXT_STEP = {
    "automatic": None,
    "human_review": "Votre dossier est transmis a un gestionnaire, qui pourra vous contacter pour completer ou "
                    "verifier certaines pieces. Aucune conclusion n'est tiree a ce stade.",
    "fraud_review": "Votre dossier fait l'objet d'une verification complementaire par un gestionnaire. Il s'agit "
                    "d'une procedure de controle habituelle, qui ne constitue en aucun cas une accusation.",
}


def render_letter(decision: Decision, store: EvidenceStore) -> str:
    inc = store.get("ev-form-incident-date")
    inc_date = inc.attributes.get("incident_date") if inc else None
    lines = [
        f"# Projet de lettre - dossier {decision.claim_id}",
        "",
        "*Document genere automatiquement a partir de donnees synthetiques. Projet a valider par un gestionnaire "
        "avant tout envoi.*",
        "",
        "Madame, Monsieur,",
        "",
        f"Nous avons examine votre declaration de sinistre{f' du {inc_date}' if inc_date else ''} "
        f"(reference {decision.claim_id}).",
        "",
        f"**Decision : {HEADLINE[decision.decision]}.**",
    ]
    body, sep, note = decision.explanation_fr.partition(" Remarque : ")
    if decision.route != "fraud_review":  # the internal fraud wording (score, signals) is not for the claimant
        lines += ["", body]
    if sep:  # source of the image findings (D-17) is always disclosed
        lines += ["", f"Remarque : {note}"]
    if decision.decision == "covered" and decision.eligible_amount_eur is not None:
        lines += ["", f"Montant pris en charge : **{decision.eligible_amount_eur:g} EUR**."]
    if step := NEXT_STEP[decision.route]:
        lines += ["", step]
    if decision.decision == "not_covered":
        lines += ["", "Si vous disposez d'elements complementaires, vous pouvez nous les transmettre en indiquant la "
                      "reference du dossier ; ils seront examines."]

    clauses = [c for c in decision.citations if c.startswith("C-")]
    if clauses:
        lines += ["", "Clauses du contrat appliquees :"]
        for cid in clauses:
            ev = next((e for e in store.by_source("contract") if e.attributes.get("clause_id") == cid), None)
            title = ev.attributes.get("title") if ev else None
            lines.append(f"- {cid}{f' ({title})' if title else ''}")
    evidence = [c for c in decision.citations if c.startswith("ev-") and not c.startswith("ev-contract-")]
    lines += ["", f"Elements du dossier pris en compte (references internes) : {', '.join(evidence) or 'aucun'}.",
              "", "Nous vous prions d'agreer, Madame, Monsieur, nos salutations distinguees.", "",
              "Le service sinistres", ""]
    return "\n".join(lines)
