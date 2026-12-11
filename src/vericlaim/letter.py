"""Decision letter drafter (owner: AI). Deterministic template, French, always a DRAFT.

Reads only the Decision + EvidenceStore + contract clauses. The customer letter never uses the word
"fraude" and never accuses: contradictions are phrased as clarifications requested. The internal note
(for the claims handler) carries the technical detail.
"""
from __future__ import annotations

from .contract import ClauseIndex
from .schemas import Decision, EvidenceStore

HEADER = "**PROJET - a valider par un gestionnaire avant envoi**\n\n"


def _clause_lines(decision: Decision, clauses: ClauseIndex) -> str:
    out = []
    for cid in decision.citations:
        c = clauses.get(cid)
        if c:
            out.append(f"- **{c.clause_id} - {c.title}** : {c.text}")
    return "\n".join(out)


def draft_letter(decision: Decision, store: EvidenceStore, clauses: ClauseIndex) -> str:
    body = f"{HEADER}Objet : votre sinistre automobile {decision.claim_id}\n\nMadame, Monsieur,\n\n"
    cl = _clause_lines(decision, clauses)
    if decision.status == "citation_invalid" or decision.status == "invalid_input":
        body += ("Nous n'avons pas pu traiter votre declaration automatiquement. Un gestionnaire reprend votre "
                 "dossier et reviendra vers vous rapidement.\n")
    elif decision.decision == "covered":
        ded = store.attr("ev-policy-deductible", "deductible_eur", 0)
        est = store.attr("ev-pdf-estimate-amount", "amount_eur", 0)
        body += (f"Nous avons le plaisir de vous informer que votre sinistre est pris en charge au titre de la "
                 f"garantie collision.\n\nMontant du devis : {est:g} EUR\nFranchise : {ded:g} EUR\n"
                 f"**Indemnisation prevue : {decision.eligible_amount_eur:g} EUR**\n\n"
                 f"Dispositions du contrat appliquees :\n{cl}\n")
    elif decision.decision == "not_covered":
        body += (f"Apres examen, nous ne pouvons pas prendre en charge ce sinistre.\n\n{decision.explanation}\n\n"
                 f"Dispositions du contrat appliquees :\n{cl}\n\nVous pouvez contester cette decision en nous "
                 "transmettant tout element complementaire.\n")
    elif decision.route == "fraud_review":
        body += ("Votre dossier necessite des verifications complementaires avant toute decision. Un gestionnaire "
                 "vous contactera pour clarifier certains elements de votre declaration (dates et montants des "
                 "pieces fournies). Aucune decision defavorable n'a ete prise a ce stade.\n")
    else:
        asks = "\n".join(f"- {w}" for w in decision.what_would_change) or "- (a preciser par le gestionnaire)"
        body += ("Votre dossier est en cours d'examen par un gestionnaire. Pour avancer, nous avons besoin "
                 f"des elements suivants :\n{asks}\n")
    body += "\nCordialement,\nLe service sinistres\n"
    internal = (f"\n---\n_Note interne (ne pas envoyer)_ : decision={decision.decision}, route={decision.route}, "
                f"fraude={decision.fraud_level} ({decision.fraud_score}), confiance={decision.confidence}, "
                f"preuves citees={', '.join(decision.citations)}.\n")
    if decision.fraud_signals:
        internal += "Signaux : " + " ; ".join(decision.fraud_signals) + "\n"
    internal += "Un score de fraude est un indice de tri, jamais une preuve.\n"
    return body + internal
