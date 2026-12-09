"""Agent Document (CODE pur pour l'instant) : lit le devis de reparation en texte.

Format du starter (`data/sample-claim/repair-estimate.txt`) :
    Reference: DEV-001
    Zone: aile avant gauche et portiere avant gauche
    Montant total TTC: 1850 EUR
    Date du devis: 2026-11-18

Les vrais PDF (scannes ou non) ne sont pas encore geres : l'agent leve `ExtractionError`.
Plus tard, un LLM pourra proposer les valeurs ; le CODE devra alors verifier qu'elles
figurent bien dans le document avant de les ajouter au store.
"""
from __future__ import annotations

import re
from datetime import date

from ..interfaces import ClaimContext, ExtractionError
from ..schemas import Evidence

_AMOUNT = re.compile(r"Montant total TTC\s*:\s*([0-9][0-9\s.,]*?)\s*EUR", re.IGNORECASE)
_DATE = re.compile(r"Date du devis\s*:\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
_ZONE = re.compile(r"^\s*Zone\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
_REF = re.compile(r"^\s*Reference\s*:\s*(\S+)", re.IGNORECASE | re.MULTILINE)


def parse_amount(raw: str) -> float:
    """'1850' -> 1850.0 ; '1 850,50' -> 1850.5 ; '1.850,50' -> 1850.5 ; '1,850.50' -> 1850.5."""
    s = raw.strip().replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):  # 1.850,50 : la virgule est decimale
            s = s.replace(".", "").replace(",", ".")
        else:  # 1,850.50 : le point est decimal
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def parse_estimate_text(text: str, filename: str) -> list[Evidence]:
    m_amount = _AMOUNT.search(text)
    if not m_amount:
        raise ExtractionError(f"{filename}: 'Montant total TTC' introuvable", "extraction_failed")
    try:
        amount = parse_amount(m_amount.group(1))
    except ValueError as exc:
        raise ExtractionError(f"{filename}: montant illisible ({m_amount.group(1)!r})", "extraction_failed") from exc

    evidences = [
        Evidence(
            evidence_id="ev-pdf-estimate-amount",
            source_type="pdf",
            source_ref=f"{filename}#Montant total TTC",
            claim=f"Le devis de reparation indique un montant de {amount:g} EUR TTC.",
            confidence=0.99,
            attributes={"amount_eur": amount},
        )
    ]
    m_date = _DATE.search(text)
    if m_date:
        try:
            date.fromisoformat(m_date.group(1))
        except ValueError:
            raise ExtractionError(f"{filename}: date du devis invalide ({m_date.group(1)})", "extraction_failed")
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-date",
                source_type="pdf",
                source_ref=f"{filename}#Date du devis",
                claim=f"Le devis est date du {m_date.group(1)}.",
                confidence=0.99,
                attributes={"estimate_date": m_date.group(1)},
            )
        )
    m_zone = _ZONE.search(text)
    if m_zone:
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-zone",
                source_ref=f"{filename}#Zone",
                source_type="pdf",
                claim=f"Le devis concerne la zone : {m_zone.group(1).strip()}.",
                confidence=0.95,
                attributes={"zone": m_zone.group(1).strip()},
            )
        )

    m_ref = _REF.search(text)
    if m_ref:
        evidences.append(
            Evidence(
                evidence_id="ev-pdf-estimate-ref",
                source_type="pdf",
                source_ref=f"{filename}#Reference",
                claim=f"Le devis porte la reference {m_ref.group(1)}.",
                confidence=1.0,
                attributes={"reference": m_ref.group(1)},
            )
        )

    return evidences


def extract_document(ctx) -> list[Evidence]:
    """Point d'entree compatible avec l'orchestrateur (prend un ClaimContext)."""
    evidences = []
    # On itère sur les pièces jointes du contexte
    for att in ctx.attachments:
        if not att.exists:
            continue
        # Si c'est le devis en texte
        if att.suffix == ".txt" and "estimate" in att.path.name:
            text = att.path.read_text(encoding="utf-8")
            # On ajoute les preuves extraites à la liste
            evidences.extend(parse_estimate_text(text, att.path.name))
    return evidences

# On crée un alias pour que l'orchestrateur (qui importe 'document_agent') fonctionne
document_agent = extract_document
