"""Auditeur de coherence : croise les preuves de l'EvidenceStore.

L'auditeur ne lit que l'EvidenceStore, jamais les pieces brutes.
Chaque probleme est un texte de la forme "CODE: explication [id1, id2]",
ou les identifiants entre crochets sont les preuves qui le justifient.
"""

import re
import unicodedata
from datetime import date
from typing import Optional

from vericlaim.models import Consistency, EvidenceStore

# Problemes graves : le dossier devient incoherent
STRONG_CODES = {"DATE_ESTIMATE_BEFORE_INCIDENT", "AMOUNT_MISMATCH"}

# Ecart relatif maximal accepte entre montant declare et devis
AMOUNT_TOLERANCE = 0.30

# Mots ignores pour comparer les zones (trop generaux pour etre significatifs)
ZONE_STOP_WORDS = {"avant", "arriere", "et"}

# Zone renvoyee par l'agent image quand il ne sait pas la determiner
UNKNOWN_ZONE = "inconnue"


def format_issue(code: str, explication: str, evidence_ids: list[str]) -> str:
    """Construit le texte d'un probleme au format "CODE: explication [ids]"."""
    return f"{code}: {explication} [{', '.join(evidence_ids)}]"


def _normalize(texte: str) -> str:
    """Minuscules et suppression des accents."""
    texte = unicodedata.normalize("NFKD", str(texte).lower())
    return "".join(c for c in texte if not unicodedata.combining(c))


def _zone_words(zone: str) -> set[str]:
    """Mots significatifs d'une zone ("pare-chocs" donne "pare" et "chocs")."""
    mots = re.split(r"[^a-z0-9]+", _normalize(zone))
    return {m for m in mots if m and m not in ZONE_STOP_WORDS}


def _attribute(store: EvidenceStore, evidence_id: str, name: str):
    """Valeur d'un attribut d'une preuve, ou None si la preuve ou l'attribut manque."""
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


def _check_dates(store: EvidenceStore) -> list[str]:
    """Le devis ne peut pas etre anterieur au sinistre."""
    date_devis = _to_date(_attribute(store, "ev-pdf-estimate-date", "estimate_date"))
    date_sinistre = _to_date(_attribute(store, "ev-form-incident-date", "incident_date"))
    if date_devis is None or date_sinistre is None or date_devis >= date_sinistre:
        return []
    return [format_issue(
        "DATE_ESTIMATE_BEFORE_INCIDENT",
        f"le devis est date du {date_devis.isoformat()}, avant le sinistre declare du {date_sinistre.isoformat()}",
        ["ev-pdf-estimate-date", "ev-form-incident-date"],
    )]


def _check_amounts(store: EvidenceStore) -> list[str]:
    """Le montant declare doit rester proche du montant du devis."""
    declare = _to_number(_attribute(store, "ev-form-declared-amount", "amount_eur"))
    devis = _to_number(_attribute(store, "ev-pdf-estimate-amount", "amount_eur"))
    if declare is None or devis is None or devis <= 0:
        return []
    ecart = abs(declare - devis) / devis
    if ecart <= AMOUNT_TOLERANCE:
        return []
    return [format_issue(
        "AMOUNT_MISMATCH",
        f"le montant declare ({declare:g} EUR) s'ecarte de {ecart:.0%} du devis ({devis:g} EUR)",
        ["ev-form-declared-amount", "ev-pdf-estimate-amount"],
    )]


def _check_damage(store: EvidenceStore) -> list[str]:
    """Si des images existent, au moins une doit montrer un dommage."""
    images = store.by_source("image")
    if not images:
        return []
    if any(img.attributes.get("damage_detected") for img in images):
        return []
    return [format_issue(
        "NO_VISIBLE_DAMAGE",
        f"aucune des {len(images)} image(s) ne montre de dommage visible",
        [img.evidence_id for img in images],
    )]


def _check_zones(store: EvidenceStore) -> list[str]:
    """La zone endommagee sur les images doit correspondre a la zone du devis."""
    zone_devis = _attribute(store, "ev-pdf-estimate-zone", "zone")
    if not zone_devis:
        return []
    mots_devis = _zone_words(zone_devis)

    # Seules les images endommagees avec une zone connue peuvent etre comparees
    images = [
        img for img in store.by_source("image")
        if img.attributes.get("damage_detected")
        and img.attributes.get("zone")
        and img.attributes.get("zone") != UNKNOWN_ZONE
    ]
    if not images or not mots_devis:
        return []

    for img in images:
        if _zone_words(img.attributes["zone"]) & mots_devis:
            return []

    zones_images = ", ".join(sorted({img.attributes["zone"] for img in images}))
    return [format_issue(
        "ZONE_MISMATCH",
        f"les zones endommagees des images ({zones_images}) ne correspondent pas a la zone du devis ({zone_devis})",
        ["ev-pdf-estimate-zone"] + [img.evidence_id for img in images],
    )]


def _check_missing_files(store: EvidenceStore) -> list[str]:
    """Les pieces jointes annoncees doivent etre disponibles."""
    manquantes = _attribute(store, "ev-form-attachments", "missing")
    if not manquantes:
        return []
    return [format_issue(
        "MISSING_FILE",
        f"piece(s) jointe(s) introuvable(s) : {', '.join(str(m) for m in manquantes)}",
        ["ev-form-attachments"],
    )]


def audit(store: EvidenceStore) -> Consistency:
    """Retourne le statut de coherence du dossier et la liste des problemes."""
    issues = (
        _check_dates(store)
        + _check_amounts(store)
        + _check_damage(store)
        + _check_zones(store)
        + _check_missing_files(store)
    )

    codes = {issue.split(":", 1)[0] for issue in issues}
    if codes & STRONG_CODES:
        status = "inconsistent"
    elif issues:
        status = "ambiguous"
    else:
        status = "consistent"
    return Consistency(status=status, issues=issues)
