"""Agent formulaire : transforme le dossier normalise en preuves structurees.

Produit les preuves issues du formulaire de declaration (source "form")
et celles issues de la police d'assurance (source "contract").
Cet agent ne lit aucun fichier : il s'appuie uniquement sur NormalizedClaim.
"""

from vericlaim.models import Evidence
from vericlaim.validation import NormalizedClaim

# Confiance attribuee a un type d'incident deduit de la description
INFERRED_TYPE_CONFIDENCE = 0.7


def _form_evidences(claim: NormalizedClaim) -> list[Evidence]:
    """Preuves issues du formulaire de declaration."""
    preuves = []

    if claim.incident_date:
        preuves.append(Evidence(
            evidence_id="ev-form-incident-date",
            source_type="form",
            source_ref="claim.json#/incident/date",
            claim=f"La date du sinistre declaree est le {claim.incident_date}.",
            confidence=1.0,
            attributes={"incident_date": claim.incident_date},
        ))

    if claim.incident_type:
        infere = "type d'incident infere" in claim.issues
        if infere:
            phrase = f"Le type d'incident deduit de la description est : {claim.incident_type}."
        else:
            phrase = f"Le type d'incident declare est : {claim.incident_type}."
        preuves.append(Evidence(
            evidence_id="ev-form-incident-type",
            source_type="form",
            source_ref="claim.json#/incident/type",
            claim=phrase,
            confidence=INFERRED_TYPE_CONFIDENCE if infere else 1.0,
            attributes={"incident_type": claim.incident_type, "inferred": infere},
        ))

    if claim.description:
        preuves.append(Evidence(
            evidence_id="ev-form-description",
            source_type="form",
            source_ref="claim.json#/incident/description",
            claim=f"La description declaree du sinistre est : \"{claim.description}\"",
            confidence=1.0,
            attributes={"description": claim.description},
        ))

    if claim.declared_amount_eur is not None:
        preuves.append(Evidence(
            evidence_id="ev-form-declared-amount",
            source_type="form",
            source_ref="claim.json#/estimated_amount_eur",
            claim=f"Le montant declare par l'assure est de {claim.declared_amount_eur:g} EUR.",
            confidence=1.0,
            attributes={"amount_eur": claim.declared_amount_eur},
        ))

    # Pieces jointes : on compte celles presentes et on liste celles introuvables
    nb_images = sum(1 for a in claim.attachments if a.exists and a.kind == "image")
    nb_documents = sum(1 for a in claim.attachments if a.exists and a.kind == "document")
    manquantes = [a.path.name for a in claim.attachments if not a.exists]
    phrase = f"Le dossier contient {nb_images} image(s) et {nb_documents} document(s) disponibles"
    if manquantes:
        phrase += f" ; {len(manquantes)} piece(s) jointe(s) introuvable(s) : {', '.join(manquantes)}."
    else:
        phrase += "."
    preuves.append(Evidence(
        evidence_id="ev-form-attachments",
        source_type="form",
        source_ref="claim.json#/attachments",
        claim=phrase,
        confidence=1.0,
        attributes={"images": nb_images, "documents": nb_documents, "missing": manquantes},
    ))

    return preuves


def _policy_evidences(claim: NormalizedClaim) -> list[Evidence]:
    """Preuves issues de la police d'assurance."""
    police = claim.policy
    if not police:
        return []

    preuves = []
    policy_id = police.get("policy_id", "inconnue")
    prefixe = f"policy:{policy_id}"

    garanties = police.get("coverage") or []
    if garanties:
        phrase = f"La police {policy_id} couvre les garanties : {', '.join(garanties)}."
    else:
        phrase = f"La police {policy_id} ne mentionne aucune garantie."
    preuves.append(Evidence(
        evidence_id="ev-policy-coverage",
        source_type="contract",
        source_ref=f"{prefixe}#coverage",
        claim=phrase,
        confidence=1.0,
        attributes={"policy_id": policy_id, "coverage": list(garanties)},
    ))

    # Periode de validite : seulement si au moins une borne est renseignee
    debut = police.get("effective_from")
    fin = police.get("effective_to")
    if debut or fin:
        periode = {}
        if debut:
            periode["effective_from"] = debut
        if fin:
            periode["effective_to"] = fin
        preuves.append(Evidence(
            evidence_id="ev-policy-period",
            source_type="contract",
            source_ref=f"{prefixe}#period",
            claim=f"La police {policy_id} est valable du {debut or '?'} au {fin or '?'}.",
            confidence=1.0,
            attributes=periode,
        ))

    franchise = police.get("deductible_eur")
    if isinstance(franchise, (int, float)) and not isinstance(franchise, bool):
        preuves.append(Evidence(
            evidence_id="ev-policy-deductible",
            source_type="contract",
            source_ref=f"{prefixe}#deductible",
            claim=f"La franchise de la police {policy_id} est de {franchise:g} EUR.",
            confidence=1.0,
            attributes={"deductible_eur": float(franchise)},
        ))

    return preuves


def run(claim: NormalizedClaim) -> list[Evidence]:
    """Retourne les preuves du formulaire et de la police."""
    return _form_evidences(claim) + _policy_evidences(claim)
