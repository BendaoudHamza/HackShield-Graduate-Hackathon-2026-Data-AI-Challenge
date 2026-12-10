"""Agregateur fraude : calcule un score de risque explicable.

Important (clause C-04) : un score eleve declenche une revue fraude par un
gestionnaire, jamais une accusation. Un signal n'est pas une preuve de fraude.

Le score combine des signaux independants : score = 1 - produit(1 - poids).
Chaque signal garde la liste des preuves de l'EvidenceStore qui le justifient.
"""

import re
import unicodedata
from datetime import date
from typing import NamedTuple, Optional

from vericlaim.consistency import audit
from vericlaim.models import EvidenceStore, Fraud, FraudSignal

# Au-dela de ce score, le dossier part en revue fraude
FRAUD_REVIEW_THRESHOLD = 0.5

# Seuil intermediaire pour le niveau "medium"
MEDIUM_THRESHOLD = 0.25

# Poids des signaux issus de l'auditeur de coherence
CONSISTENCY_WEIGHTS = {
    "DATE_ESTIMATE_BEFORE_INCIDENT": 0.40,
    "AMOUNT_MISMATCH": 0.35,
    "NO_VISIBLE_DAMAGE": 0.20,
    "ZONE_MISMATCH": 0.15,
}

# Signaux propres a la fraude
HIGH_AMOUNT_WEIGHT = 0.10
HIGH_AMOUNT_EUR = 5000
VAGUE_NARRATIVE_WEIGHT = 0.10
VAGUE_WORDS = ("alleged", "overnight", "unknown", "suppose", "pendant la nuit", "inconnu", "sans temoin")
EARLY_CLAIM_WEIGHT = 0.10
EARLY_CLAIM_DAYS = 30

# Garantie de la police necessaire pour chaque type d'incident
REQUIRED_COVERAGE = {"collision": "collision_damage"}

# Signal ajoute quand le contrat exclut le sinistre
NOT_APPLICABLE_SIGNAL = "NOT_APPLICABLE : sinistre exclu par le contrat, evaluation de fraude sans objet"

# Format d'un probleme de coherence : "CODE: explication [id1, id2]"
ISSUE_RE = re.compile(r"^([A-Z_]+):\s*(.*?)\s*\[([^\]]*)\]\s*$")


def _normalize(texte: str) -> str:
    """Minuscules et suppression des accents."""
    texte = unicodedata.normalize("NFKD", str(texte).lower())
    return "".join(c for c in texte if not unicodedata.combining(c))


def _attribute(store: EvidenceStore, evidence_id: str, name: str):
    preuve = store.get(evidence_id)
    if preuve is None:
        return None
    return preuve.attributes.get(name)


def _to_date(valeur):
    try:
        return date.fromisoformat(str(valeur))
    except (TypeError, ValueError):
        return None


class Exclusion(NamedTuple):
    """Motif d'exclusion du sinistre par le contrat."""
    clause: str
    evidence_ids: list[str]
    explanation: str


def contract_exclusion(store: EvidenceStore) -> Optional[Exclusion]:
    """Retourne le motif d'exclusion du sinistre par le contrat, ou None.

    Trois cas : panne mecanique (clause C-02), garantie absente de la police pour
    le type declare, ou sinistre hors de la periode de validite (clause C-01).
    L'arbitre utilise aussi cette fonction : refus et evaluation de fraude
    reposent ainsi sur la meme regle.
    """
    type_incident = str(_attribute(store, "ev-form-incident-type", "incident_type") or "").lower()
    garanties = _attribute(store, "ev-policy-coverage", "coverage") or []

    if "mechanical" in type_incident:
        return Exclusion(
            "C-02", ["ev-form-incident-type", "ev-policy-coverage"],
            "Le sinistre declare est une panne mecanique sans collision, exclue de la garantie "
            "dommages collision (clause C-02).",
        )

    garantie = REQUIRED_COVERAGE.get(type_incident)
    if garantie is None:
        # Type non traite automatiquement : ce n'est pas une exclusion
        return None

    if garantie not in garanties:
        return Exclusion(
            "C-01", ["ev-form-incident-type", "ev-policy-coverage"],
            "La police ne comprend pas la garantie dommages collision (clause C-01).",
        )

    sinistre = _to_date(_attribute(store, "ev-form-incident-date", "incident_date"))
    debut = _to_date(_attribute(store, "ev-policy-period", "effective_from"))
    fin = _to_date(_attribute(store, "ev-policy-period", "effective_to"))
    if sinistre and ((debut and sinistre < debut) or (fin and sinistre > fin)):
        return Exclusion(
            "C-01", ["ev-form-incident-date", "ev-policy-period"],
            f"Le sinistre du {sinistre.isoformat()} est survenu hors de la periode de validite "
            "de la police (clause C-01).",
        )
    return None


def _consistency_signals(store: EvidenceStore) -> list[FraudSignal]:
    """Reprend les problemes de coherence qui ont un poids de fraude."""
    # L'audit est deterministe : on le relance pour ne pas dependre de l'ordre des etapes
    issues = store.consistency.issues or audit(store).issues
    signaux = []
    for issue in issues:
        match = ISSUE_RE.match(issue)
        if not match:
            continue
        code, explication, ids = match.groups()
        if code not in CONSISTENCY_WEIGHTS:
            continue
        signaux.append(FraudSignal(
            code=code,
            weight=CONSISTENCY_WEIGHTS[code],
            explanation=explication,
            evidence_ids=[i.strip() for i in ids.split(",") if i.strip()],
        ))
    return signaux


def _high_amount_signal(store: EvidenceStore) -> list[FraudSignal]:
    montant = _attribute(store, "ev-form-declared-amount", "amount_eur")
    if isinstance(montant, bool) or not isinstance(montant, (int, float)) or montant <= HIGH_AMOUNT_EUR:
        return []
    return [FraudSignal(
        code="HIGH_AMOUNT",
        weight=HIGH_AMOUNT_WEIGHT,
        explanation=f"le montant declare ({montant:g} EUR) depasse {HIGH_AMOUNT_EUR} EUR",
        evidence_ids=["ev-form-declared-amount"],
    )]


def _vague_narrative_signal(store: EvidenceStore) -> list[FraudSignal]:
    description = _attribute(store, "ev-form-description", "description")
    if not description:
        return []
    texte = _normalize(description)
    trouves = [mot for mot in VAGUE_WORDS if mot in texte]
    if not trouves:
        return []
    return [FraudSignal(
        code="VAGUE_NARRATIVE",
        weight=VAGUE_NARRATIVE_WEIGHT,
        explanation=f"la description reste imprecise ({', '.join(trouves)})",
        evidence_ids=["ev-form-description"],
    )]


def _early_claim_signal(store: EvidenceStore) -> list[FraudSignal]:
    debut = _to_date(_attribute(store, "ev-policy-period", "effective_from"))
    sinistre = _to_date(_attribute(store, "ev-form-incident-date", "incident_date"))
    if debut is None or sinistre is None:
        return []
    jours = (sinistre - debut).days
    # Un sinistre avant le debut du contrat releve de la couverture, pas de ce signal
    if jours < 0 or jours >= EARLY_CLAIM_DAYS:
        return []
    return [FraudSignal(
        code="EARLY_CLAIM",
        weight=EARLY_CLAIM_WEIGHT,
        explanation=f"le sinistre survient {jours} jour(s) apres le debut du contrat",
        evidence_ids=["ev-form-incident-date", "ev-policy-period"],
    )]


def _level(score: float, store: EvidenceStore) -> str:
    if score >= FRAUD_REVIEW_THRESHOLD:
        return "high"
    # Sans devis ou sans image, un score bas ne prouve pas l'absence de risque
    if store.get("ev-pdf-estimate-amount") is None or not store.by_source("image"):
        return "unknown"
    if score >= MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def score(store: EvidenceStore) -> Fraud:
    """Calcule le score de fraude explicable a partir de l'EvidenceStore."""
    details = (
        _consistency_signals(store)
        + _high_amount_signal(store)
        + _vague_narrative_signal(store)
        + _early_claim_signal(store)
    )

    produit = 1.0
    for signal in details:
        produit *= 1 - signal.weight
    valeur = round(1 - produit, 3)

    if details:
        textes = [f"{s.code} (+{s.weight:.2f}) : {s.explanation}" for s in details]
    else:
        textes = ["Aucun signal de fraude detecte."]

    # Sinistre exclu par le contrat : il ne sera pas indemnise, donc il n'y a aucun
    # paiement a proteger et une revue fraude n'aurait pas d'objet. On garde les
    # signaux detectes pour la transparence, mais le niveau est force a "low" et
    # l'arbitre ne declenche jamais de revue fraude pour ce dossier.
    if contract_exclusion(store) is not None:
        textes.append(NOT_APPLICABLE_SIGNAL)
        return Fraud(score=valeur, signals=textes, details=details, level="low")

    return Fraud(score=valeur, signals=textes, details=details, level=_level(valeur, store))
