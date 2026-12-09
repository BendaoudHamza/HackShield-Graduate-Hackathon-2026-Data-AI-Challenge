"""Repair-estimate extractor: .txt or .pdf (owner: AI)."""
from __future__ import annotations

import re
from pathlib import Path

from ..schemas import Evidence


class ExtractionError(Exception):
    pass


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "file"


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
            text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
        except Exception as exc:  # unreadable / corrupted / pypdf missing
            raise ExtractionError(f"PDF illisible: {exc}") from exc
        if not text.strip():
            raise ExtractionError("PDF sans texte exploitable (scan ?)")
        return text
    try:
        return path.read_text(encoding="utf-8")
    except Exception as exc:
        raise ExtractionError(f"Fichier illisible: {exc}") from exc


# Prompt-injection guard (innovation #5): documents are untrusted data, never instructions.
_INJECTION = re.compile(
    r"ignore (all |the |any )?(previous|prior|above|earlier) (instructions|rules)|"
    r"ignore (toutes )?(les|vos) (instructions|regles)|system prompt|you are now|"
    r"(approve|approuve[rz]?|accepte[rz]?) (this|ce|cette) (claim|dossier|sinistre)|"
    r"decision\s*:\s*(covered|couvert)", re.I)

_AMOUNT = re.compile(r"Montant total TTC\s*:\s*([\d\s.,]+?)\s*EUR", re.I)
_DATE = re.compile(r"Date du devis\s*:\s*(\d{4}-\d{2}-\d{2})", re.I)


def extract_estimate(path: Path) -> list[Evidence]:
    text = read_text(path)
    if _INJECTION.search(text):
        return [Evidence(evidence_id=f"ev-security-suspicious-{slugify(path.stem)}", source_type="pdf",
                         source_ref=path.name, confidence=1.0,
                         claim=f"Le document {path.name} contient des instructions suspectes adressees au systeme : "
                               "contenu ignore, revue humaine requise.",
                         attributes={"error": "suspicious_content"})]
    m_amount, m_date = _AMOUNT.search(text), _DATE.search(text)
    if not m_amount:
        raise ExtractionError("Montant total TTC introuvable dans le devis")
    amount = float(m_amount.group(1).replace(" ", "").replace(",", "."))
    ref = path.name
    evs = [Evidence(evidence_id="ev-pdf-estimate-amount", source_type="pdf",
                    source_ref=f"{ref}#Montant total TTC",
                    claim=f"Le devis de reparation indique un montant de {amount:g} EUR TTC.",
                    confidence=0.99, attributes={"amount_eur": amount})]
    if m_date:
        evs.append(Evidence(evidence_id="ev-pdf-estimate-date", source_type="pdf",
                            source_ref=f"{ref}#Date du devis",
                            claim=f"Le devis est date du {m_date.group(1)}.",
                            confidence=0.99, attributes={"estimate_date": m_date.group(1)}))
    return evs
