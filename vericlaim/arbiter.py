"""Arbitre : produit la decision finale a partir de l'EvidenceStore.

Regle d'architecture : l'arbitre est aveugle aux pieces brutes. Ce module ne lit
aucun fichier ; sa seule entree est un EvidenceStore deja valide.
Chaque citation de la decision doit exister dans l'EvidenceStore
(identifiant de preuve ou identifiant de clause).

Les regles sont appliquees dans un ordre fixe :
0. dossier invalide        -> revue humaine
1. couverture du contrat   -> refus automatique ou revue humaine
2. piece manquante         -> revue humaine (jamais une preuve de fraude, clause C-03)
3. risque de fraude        -> revue fraude (jamais une accusation, clause C-04)
4. ambiguite               -> revue humaine
5. sinon                   -> prise en charge automatique, franchise deduite (C-05)
"""

import re
from datetime import date
from typing import Optional

from vericlaim.fraud import FRAUD_REVIEW_THRESHOLD
from vericlaim.models import Decision, EvidenceStore

# Confiance fixe d'un dossier invalide
INVALID_INPUT_CONFIDENCE = 0.3

# Confiance utilisee quand aucune preuve n'est citee
DEFAULT_CONFIDENCE = 0.5

# En dessous de ce seuil, une preuve est jugee trop incertaine
LOW_CONFIDENCE = 0.5

LETTER_FOOTER = "PROJET GENERE AUTOMATIQUEMENT - A VALIDER PAR UN GESTIONNAIRE"

# Partie "[id1, id2]" a la fin d'un probleme de coherence
ISSUE_IDS_RE = re.compile(r"\[([^\]]*)\]\s*$")


# ---------------------------------------------------------------------------
# Lecture de l'EvidenceStore
# ---------------------------------------------------------------------------

def _attribute(store: EvidenceStore, evidence_id: str, name: str):
    """Valeur d'un attribut d'une preuve, ou None."""
    preuve = store.get(evidence_id)
    if preuve is None:
        return None
    return preuve.attributes.get(name)


def _to_date(valeur) -> Optional[date]:
    try:
        return date.fromisoformat(str(valeur))
    except (TypeError, ValueError):
        return None


def _to_number(valeur) -> Optional[float]:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return None
    return float(valeur)


def _known_ids(store: EvidenceStore) -> set[str]:
    """Tout ce qui peut etre cite : identifiants de preuves et de clauses."""
    return {e.evidence_id for e in store.evidences} | store.clause_ids()


def _existing(store: EvidenceStore, ids: list[str]) -> list[str]:
    """Garde les citations qui existent dans le store, sans doublon, dans l'ordre."""
    connus = _known_ids(store)
    resultat = []
    for i in ids:
        if i in connus and i not in resultat:
            resultat.append(i)
    return resultat


def _citation_confidence(store: EvidenceStore, citations: list[str]) -> float:
    """Minimum des confiances des preuves et des clauses citees."""
    confiances = []
    for citation in citations:
        preuve = store.get(citation)
        if preuve is not None:
            confiances.append(preuve.confidence)
            continue
        # Une clause (ex. C-01) est portee par une preuve "contract"
        for clause in store.by_source("contract"):
            if clause.attributes.get("clause_id") == citation:
                confiances.append(clause.confidence)
    return min(confiances) if confiances else DEFAULT_CONFIDENCE


def _issue_ids(issue: str) -> list[str]:
    """Identifiants de preuves entre crochets a la fin d'un probleme de coherence."""
    match = ISSUE_IDS_RE.search(issue)
    if not match:
        return []
    return [i.strip() for i in match.group(1).split(",") if i.strip()]


def _issue_text(issue: str) -> str:
    """Probleme de coherence sans la liste d'identifiants."""
    return ISSUE_IDS_RE.sub("", issue).strip()


# ---------------------------------------------------------------------------
# Construction de la decision
# ---------------------------------------------------------------------------

def _make(store: EvidenceStore, decision: str, route: str, citations: list[str],
          explanation: str, confidence: Optional[float] = None,
          eligible: Optional[float] = None) -> Decision:
    """Assemble une Decision en recopiant les informations de fraude du store."""
    if confidence is None:
        confidence = _citation_confidence(store, citations)
    return Decision(
        claim_id=store.claim_id,
        decision=decision,
        route=route,
        fraud_score=store.fraud.score,
        fraud_risk=store.fraud.level,
        fraud_signals=list(store.fraud.details),
        eligible_amount_eur=eligible,
        citations=citations,
        confidence=round(max(0.0, min(1.0, confidence)), 3),
        needs_human_review=route != "automatic",
        explanation=explanation,
        errors=list(store.errors),
    )


def _human_review(store: EvidenceStore, citations: list[str], explanation: str) -> Decision:
    return _make(store, "undetermined", "human_review", _existing(store, citations), explanation)


def _rule_invalid_input(store: EvidenceStore) -> Optional[Decision]:
    """Regle 0 : dossier invalide."""
    erreurs = [e for e in store.errors if e.startswith("invalid_input")]
    if not erreurs:
        return None
    explication = "Le dossier est incomplet ou invalide : " + " ; ".join(erreurs) + "."
    return _make(store, "undetermined", "human_review", [], explication,
                 confidence=INVALID_INPUT_CONFIDENCE)


def _rule_coverage(store: EvidenceStore) -> Optional[Decision]:
    """Regle 1 : type d'incident, garantie et periode de validite."""
    type_incident = str(_attribute(store, "ev-form-incident-type", "incident_type") or "").lower()
    garanties = _attribute(store, "ev-policy-coverage", "coverage") or []
    clauses = store.clause_ids()

    def refus(citations: list[str], clause: str, explication: str) -> Decision:
        # Un refus doit s'appuyer sur la clause retrouvee dans le contrat
        if clause not in clauses:
            return _human_review(
                store, citations,
                f"{explication} La clause {clause} n'a pas ete retrouvee dans le contrat : "
                "verification par un gestionnaire necessaire.",
            )
        return _make(store, "not_covered", "automatic", _existing(store, citations + [clause]), explication)

    if "mechanical" in type_incident:
        return refus(
            ["ev-form-incident-type", "ev-policy-coverage"], "C-02",
            "Le sinistre declare est une panne mecanique sans collision, exclue de la garantie "
            "dommages collision (clause C-02).",
        )

    if type_incident == "collision":
        if "collision_damage" not in garanties:
            return refus(
                ["ev-form-incident-type", "ev-policy-coverage"], "C-01",
                "La police ne comprend pas la garantie dommages collision (clause C-01).",
            )

        sinistre = _to_date(_attribute(store, "ev-form-incident-date", "incident_date"))
        debut = _to_date(_attribute(store, "ev-policy-period", "effective_from"))
        fin = _to_date(_attribute(store, "ev-policy-period", "effective_to"))
        if sinistre and ((debut and sinistre < debut) or (fin and sinistre > fin)):
            return refus(
                ["ev-form-incident-date", "ev-policy-period"], "C-01",
                f"Le sinistre du {sinistre.isoformat()} est survenu hors de la periode de validite "
                "de la police (clause C-01).",
            )
        return None

    # Type absent ou non pris en charge par les regles automatiques
    return _human_review(
        store, ["ev-form-incident-type"],
        f"Le type d'incident ({type_incident or 'non renseigne'}) n'est pas traite automatiquement : "
        "examen par un gestionnaire necessaire.",
    )


def _rule_missing_evidence(store: EvidenceStore) -> Optional[Decision]:
    """Regle 2 : piece manquante -> revue humaine, sans presumer de fraude."""
    manquants = []
    if store.get("ev-pdf-estimate-amount") is None:
        manquants.append("devis de reparation")
    if not store.by_source("image"):
        manquants.append("photo des dommages")
    if store.get("ev-form-description") is None:
        manquants.append("description du sinistre")
    if not manquants:
        return None

    explication = (
        f"Piece(s) manquante(s) : {', '.join(manquants)}. "
        "Une piece manquante ne prouve pas une fraude : le dossier doit etre complete "
        "et examine par un gestionnaire (clause C-03)."
    )
    autres = [_issue_text(i) for i in store.consistency.issues]
    if autres:
        explication += " Autres points releves : " + " ; ".join(autres) + "."
    return _human_review(store, ["ev-form-attachments", "C-03"], explication)


def _rule_fraud(store: EvidenceStore) -> Optional[Decision]:
    """Regle 3 : risque eleve ou incoherence forte -> revue fraude."""
    if store.fraud.score < FRAUD_REVIEW_THRESHOLD and store.consistency.status != "inconsistent":
        return None

    ids = [i for signal in store.fraud.details for i in signal.evidence_ids]
    citations = _existing(store, ids + ["C-01", "C-04"])
    signaux = [f"{s.code} ({s.explanation})" for s in store.fraud.details]
    explication = (
        f"Score de risque {store.fraud.score:.2f}, statut de coherence : {store.consistency.status}. "
        f"Signaux : {' ; '.join(signaux) if signaux else 'aucun'}. "
        "Un signal n'est pas une preuve de fraude : une verification complementaire "
        "par un gestionnaire est necessaire (clause C-04)."
    )
    return _make(store, "undetermined", "fraud_review", citations, explication)


def _rule_ambiguous(store: EvidenceStore) -> Optional[Decision]:
    """Regle 4 : dossier ambigu ou preuve trop incertaine -> revue humaine."""
    if store.consistency.status == "ambiguous":
        ids = [i for issue in store.consistency.issues for i in _issue_ids(issue)]
        textes = [_issue_text(i) for i in store.consistency.issues]
        return _human_review(
            store, ids,
            "Le dossier presente des ambiguites : " + " ; ".join(textes) + ".",
        )

    incertaines = [e for e in store.evidences if e.confidence < LOW_CONFIDENCE]
    if incertaines:
        return _human_review(
            store, [e.evidence_id for e in incertaines],
            "Certaines preuves sont trop incertaines pour une decision automatique : "
            + ", ".join(f"{e.evidence_id} ({e.confidence:.2f})" for e in incertaines) + ".",
        )
    return None


def _rule_covered(store: EvidenceStore) -> Decision:
    """Regle 5 : prise en charge automatique, franchise deduite."""
    devis = _to_number(_attribute(store, "ev-pdf-estimate-amount", "amount_eur"))
    franchise = _to_number(_attribute(store, "ev-policy-deductible", "deductible_eur"))
    clauses = store.clause_ids()

    manque = []
    if devis is None:
        manque.append("montant du devis")
    if franchise is None:
        manque.append("franchise de la police")
    manque += [c for c in ("C-01", "C-05") if c not in clauses]
    if manque:
        return _human_review(
            store, ["ev-pdf-estimate-amount", "ev-policy-deductible"],
            f"Elements manquants pour calculer la prise en charge : {', '.join(manque)}.",
        )

    eligible = max(0.0, devis - franchise)
    images_dommage = [
        img.evidence_id for img in store.by_source("image")
        if img.attributes.get("damage_detected")
    ]
    citations = _existing(
        store,
        ["ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-deductible"]
        + images_dommage + ["C-01", "C-05"],
    )

    explication = (
        "Collision couverte (clause C-01). "
        f"Montant eligible : devis de {devis:g} EUR moins la franchise de {franchise:g} EUR, "
        f"soit {eligible:g} EUR (clause C-05)."
    )
    if store.get("ev-policy-period") is None:
        explication += " La periode de validite de la police n'est pas fournie : elle n'a pas pu etre verifiee."

    confiance = _citation_confidence(store, citations) * (1 - store.fraud.score / 2)
    return _make(store, "covered", "automatic", citations, explication,
                 confidence=confiance, eligible=eligible)


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------

def validate_citations(decision: Decision, store: EvidenceStore) -> list[str]:
    """Retourne les citations absentes de l'EvidenceStore (liste vide si tout est valide)."""
    connus = _known_ids(store)
    a_verifier = list(decision.citations)
    for signal in decision.fraud_signals:
        a_verifier += signal.evidence_ids

    invalides = []
    for citation in a_verifier:
        if citation not in connus and citation not in invalides:
            invalides.append(citation)

    # Une decision automatique doit toujours etre justifiee
    if decision.route == "automatic" and not decision.citations:
        invalides.append("<decision automatique sans citation>")
    return invalides


def letter(decision: Decision) -> str:
    """Projet de lettre en francais adresse a l'assure."""
    lignes = [f"Objet : votre dossier de sinistre {decision.claim_id}", "", "Madame, Monsieur,", ""]

    if decision.decision == "covered":
        montant = decision.eligible_amount_eur or 0
        lignes.append(
            "Nous avons le plaisir de vous informer que votre sinistre est pris en charge. "
            f"Le montant retenu s'eleve a {montant:g} EUR, franchise contractuelle deduite."
        )
    elif decision.decision == "not_covered":
        lignes.append(
            "Apres examen de votre dossier, nous ne pouvons pas donner une suite favorable "
            f"a votre demande. Motif : {decision.explanation}"
        )
    elif decision.route == "fraud_review":
        lignes.append(
            "Votre dossier necessite une verification complementaire avant toute decision. "
            "Cette etape est habituelle lorsque certaines informations doivent etre confirmees "
            "et ne remet pas en cause votre bonne foi. Un gestionnaire pourra vous contacter "
            "pour obtenir des precisions."
        )
    else:
        lignes.append(
            "Votre dossier est en cours d'examen par un gestionnaire. "
            f"{decision.explanation} "
            "Merci de nous transmettre les pieces manquantes eventuelles afin d'accelerer le traitement."
        )

    lignes += ["", "Nous restons a votre disposition pour toute question.", "",
               "Le service sinistres", "", LETTER_FOOTER]
    return "\n".join(lignes)


def decide(store: EvidenceStore) -> Decision:
    """Applique les regles dans l'ordre et retourne la decision avec son projet de lettre."""
    decision = (
        _rule_invalid_input(store)
        or _rule_coverage(store)
        or _rule_missing_evidence(store)
        or _rule_fraud(store)
        or _rule_ambiguous(store)
        or _rule_covered(store)
    )

    # Garde-fou : une citation inexistante empeche toute decision automatique
    invalides = validate_citations(decision, store)
    if invalides:
        decision = decision.model_copy(update={
            "decision": "undetermined",
            "route": "human_review",
            "needs_human_review": True,
            "eligible_amount_eur": None,
            "errors": decision.errors + [f"citation_invalid: {', '.join(invalides)}"],
        })

    decision.letter_draft = letter(decision)
    return decision
