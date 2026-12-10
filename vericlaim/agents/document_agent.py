"""Agent document : extrait les informations d'un devis de reparation.

Lit un devis texte (.txt) ou PDF (.pdf) et produit des preuves de source "pdf" :
montant total TTC, date du devis et zone reparee.
Si aucun montant n'est trouve, l'agent leve ExtractionFailed.
"""

import re
from pathlib import Path

from vericlaim.models import Evidence


class ExtractionFailed(Exception):
    """Le document n'a pas permis d'extraire les informations attendues."""


# Expressions regulieres, insensibles a la casse
AMOUNT_RE = re.compile(r"montant\s+total\s+ttc\s*:\s*([0-9][0-9 ]*(?:[.,][0-9]+)?)\s*(?:eur|€)?", re.IGNORECASE)
DATE_RE = re.compile(r"date\s+du\s+devis\s*:\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
ZONE_RE = re.compile(r"zone\s*:\s*(.+)", re.IGNORECASE)


def _read_text(path: Path) -> str:
    """Retourne le texte du document ; leve ExtractionFailed si illisible."""
    try:
        if path.suffix.lower() == ".pdf":
            # Import local : pypdf n'est necessaire que pour les PDF
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception as erreur:
        raise ExtractionFailed(f"lecture impossible de {path.name} ({erreur})") from erreur


def _parse_amount(texte: str) -> float:
    """Convertit '1 850,00' ou '1850.5' en nombre."""
    return float(texte.replace(" ", "").replace(",", "."))


def run(path: Path, index: int = 1) -> list[Evidence]:
    """Extrait les preuves d'un devis ; index > 1 ajoute un suffixe aux identifiants."""
    path = Path(path)
    texte = _read_text(path)
    suffixe = f"-{index}" if index > 1 else ""
    nom = path.name

    match_montant = AMOUNT_RE.search(texte)
    if not match_montant:
        raise ExtractionFailed(f"aucun montant total TTC trouve dans {nom}")
    try:
        montant = _parse_amount(match_montant.group(1))
    except ValueError as erreur:
        raise ExtractionFailed(f"montant illisible dans {nom}") from erreur

    preuves = [Evidence(
        evidence_id=f"ev-pdf-estimate-amount{suffixe}",
        source_type="pdf",
        source_ref=f"{nom}#Montant total TTC",
        claim=f"Le devis de reparation indique un montant de {montant:g} EUR TTC.",
        confidence=0.99,
        attributes={"amount_eur": montant},
    )]

    match_date = DATE_RE.search(texte)
    if match_date:
        date_devis = match_date.group(1)
        preuves.append(Evidence(
            evidence_id=f"ev-pdf-estimate-date{suffixe}",
            source_type="pdf",
            source_ref=f"{nom}#Date du devis",
            claim=f"Le devis de reparation est date du {date_devis}.",
            confidence=0.95,
            attributes={"estimate_date": date_devis},
        ))

    match_zone = ZONE_RE.search(texte)
    if match_zone:
        zone = match_zone.group(1).strip().lower()
        if zone:
            preuves.append(Evidence(
                evidence_id=f"ev-pdf-estimate-zone{suffixe}",
                source_type="pdf",
                source_ref=f"{nom}#Zone",
                claim=f"Le devis de reparation concerne la zone : {zone}.",
                confidence=0.9,
                attributes={"zone": zone},
            ))

    return preuves
