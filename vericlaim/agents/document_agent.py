"""Agent document : extrait les champs d'un devis / facture (PDF ou texte).

Extraction deterministe et tracable, fondee sur la STRUCTURE du document plutot que
sur une liste figee de libelles :

- montant : toutes les sommes accompagnees d'une devise sont reperees, puis classees
  selon le sens de leur ligne (TTC / a payer / du / total > total seul ; HT, TVA,
  acompte, remise exclus). A defaut de libelle, la plus grande somme est retenue avec
  une confiance reduite ;
- date : formats numeriques et mois en toutes lettres (FR/EN) ; la date d'une ligne
  d'emission est privilegiee ;
- zone : ligne libellee si elle existe, sinon zones detectees dans tout le document
  (confiance reduite).

Chaque champ garde sa ligne source dans `source_ref`.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from ..models import Attachment, ErrorState, Evidence, PipelineIssue
from ..text_utils import extract_zones, normalize, slug

# --------------------------------------------------------------------------- montants

_NUM = r"\d{1,3}(?:[  .,']\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
MONEY_RE = re.compile(
    rf"(?:(?P<a1>{_NUM})\s*(?:€|eur\b|euros?\b))|(?:(?:€|eur\b)\s*(?P<a2>{_NUM}))",
    re.IGNORECASE,
)
STRONG_LABELS = ["ttc", "a payer", "net a payer", "amount due", "balance due", "total due", "grand total",
                 "total amount", "montant total", "total general", "reste a payer", "montant du", "to pay"]
WEAK_LABELS = ["total", "montant", "amount", "sum", "somme", "prix"]
EXCLUDED_LABELS = [r"\bht\b", r"\btva\b", r"\bvat\b", "hors tax", "sous-total", "subtotal", "acompte", "deposit",
                   "remise", "discount", "franchise", "deductible"]


def parse_amount(s: str) -> float:
    s = s.replace(" ", " ").replace("'", " ").strip()
    if "," in s and "." in s:  # le dernier separateur est la decimale
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(" ", "").replace(",", ".")
        else:
            s = s.replace(",", "").replace(" ", "")
        return float(s)
    s = s.replace(" ", "")
    for sep in (",", "."):
        if sep in s:
            head, _, tail = s.rpartition(sep)
            if s.count(sep) == 1 and len(tail) in (1, 2):
                return float(head.replace(sep, "") + "." + tail)
            return float(s.replace(sep, ""))  # separateur de milliers
    return float(s)


def find_amount(text: str) -> tuple[float, int, float] | None:
    """Retourne (montant, index de ligne, confiance) ou None."""
    candidates = []
    for i, line in enumerate(text.splitlines()):
        n = normalize(line)
        for m in MONEY_RE.finditer(line):
            try:
                value = parse_amount(m.group("a1") or m.group("a2"))
            except ValueError:
                continue
            if value <= 0:
                continue
            if any(re.search(p, n) for p in EXCLUDED_LABELS) and not any(k in n for k in ("ttc", "general")):
                prio = -1
            elif any(k in n for k in STRONG_LABELS):
                prio = 2
            elif any(k in n for k in WEAK_LABELS):
                prio = 1
            else:
                prio = 0
            candidates.append((prio, value, i))
    if not candidates:
        return None
    prio, value, line = max(candidates, key=lambda c: (c[0], c[1]))
    if prio < 0:
        return None
    return value, line, {2: 0.97, 1: 0.9, 0: 0.6}[prio]


# --------------------------------------------------------------------------- dates

MONTHS = {
    **{m: i for i, m in enumerate(["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
                                   "septembre", "octobre", "novembre", "decembre"], 1)},
    **{m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                   "september", "october", "november", "december"], 1)},
    **{m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                   "dec"], 1)},
    "fev": 2, "avr": 4, "juil": 7, "sept": 9, "janv": 1, "fevr": 2, "dec.": 12,
}
_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True)).replace(".", r"\.")
DATE_PATTERNS = [
    (re.compile(r"\b(?P<y>20\d{2})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b"), "num"),
    (re.compile(r"\b(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<y>20\d{2})\b"), "num"),
    (re.compile(rf"\b(?P<d>\d{{1,2}})(?:er)?\s+(?P<mon>{_MONTH_ALT})\.?\s+(?P<y>20\d{{2}})\b"), "txt"),
    (re.compile(rf"\b(?P<mon>{_MONTH_ALT})\.?\s+(?P<d>\d{{1,2}}),?\s+(?P<y>20\d{{2}})\b"), "txt"),
]
DATE_LABELS = ["date", "emis", "issued", "etabli", "fait le", "dated", "edite", "emission", "le "]


def find_date(text: str) -> tuple[date, int, float] | None:
    found = []
    for i, line in enumerate(text.splitlines()):
        n = normalize(line)
        for rx, kind in DATE_PATTERNS:
            for m in rx.finditer(n):
                try:
                    month = int(m.group("m")) if kind == "num" else MONTHS[m.group("mon").rstrip(".")]
                    d = date(int(m.group("y")), month, int(m.group("d")))
                except (ValueError, KeyError):
                    continue
                labelled = any(n.startswith(k) or f" {k}" in f" {n}" for k in DATE_LABELS)
                found.append((labelled, -i, d, i))
    if not found:
        return None
    labelled, _, d, line = max(found)  # date libellee en priorite, sinon la premiere du document
    return d, line, 0.97 if labelled else 0.75


# --------------------------------------------------------------------------- zone

ZONE_LABELS = re.compile(
    r"^\s*(zones?|pieces?(?:\s+concernees)?|parts?|elements?(?:\s+\w+)?|repair\s+area|damaged\s+area|affected\s+area|"
    r"travaux|prestations?|designation|description(?:\s+of\s+work)?|intervention(?:\s+sur)?|localisation|"
    r"location|area)\s*[:=-]\s*(?P<zone>.+)$",
    re.IGNORECASE,
)


def find_zone(text: str) -> tuple[str, list[str], int, float] | None:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = ZONE_LABELS.match(normalize(line))
        if m:
            z = sorted(extract_zones(m.group("zone")))
            if z:
                return line.split(":", 1)[-1].strip() if ":" in line else m.group("zone"), z, i, 0.95
    # repli : zones mentionnees ailleurs (hors en-tete, montants et dates)
    for i, line in enumerate(lines):
        n = normalize(line)
        if i == 0 or MONEY_RE.search(line) or any(k in n for k in ("vehicule", "vehicle", "reference")):
            continue
        z = sorted(extract_zones(line))
        if z:
            return line.strip(), z, i, 0.7
    return None


# --------------------------------------------------------------------------- lecture

def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader  # import local : dependance optionnelle

        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    raw = path.read_bytes()
    if b"\x00" in raw[:1024]:
        raise ValueError("contenu binaire inattendu")
    return raw.decode("utf-8", errors="strict")


def run(attachments: list[Attachment]) -> tuple[list[Evidence], list[PipelineIssue]]:
    evidences: list[Evidence] = []
    issues: list[PipelineIssue] = []

    for att in attachments:
        if att.kind not in ("pdf", "text") or not att.exists:
            continue
        path = Path(att.path)
        name = path.name
        base = f"ev-pdf-{slug(path.stem)}"
        try:
            text = read_text(path)
        except Exception as exc:  # fichier corrompu, encodage, PDF chiffre...
            issues.append(PipelineIssue(state=ErrorState.LOW_QUALITY, step="document_agent",
                                        message=f"Document illisible ({exc.__class__.__name__}).",
                                        source_ref=name))
            continue
        if len(text.strip()) < 20:
            issues.append(PipelineIssue(state=ErrorState.LOW_QUALITY, step="document_agent",
                                        message="Document vide ou quasi vide.", source_ref=name))
            continue

        norm = normalize(text)
        doc_type = ("repair_estimate" if any(k in norm for k in ("devis", "estimate", "quote", "quotation"))
                    else "invoice" if any(k in norm for k in ("facture", "invoice")) else "other")
        evidences.append(Evidence(
            evidence_id=f"{base}-type", source_type="pdf", source_ref=f"{name}#L1",
            claim=f"Le document {name} est identifie comme : {doc_type}.",
            confidence=0.95 if doc_type != "other" else 0.5,
            attributes={"kind": "document_type", "document_type": doc_type},
        ))

        missing = []
        amt = find_amount(text)
        if amt:
            value, line, conf = amt
            evidences.append(Evidence(
                evidence_id=f"{base}-amount", source_type="pdf", source_ref=f"{name}#L{line + 1}",
                claim=f"Le document {name} indique un montant total de {value:g} EUR.",
                confidence=conf, attributes={"kind": "estimate_amount", "amount_eur": value},
            ))
        else:
            missing.append("montant")

        dt = find_date(text)
        if dt:
            d, line, conf = dt
            evidences.append(Evidence(
                evidence_id=f"{base}-date", source_type="pdf", source_ref=f"{name}#L{line + 1}",
                claim=f"Le document {name} est date du {d.isoformat()}.",
                confidence=conf, attributes={"kind": "estimate_date", "date": d.isoformat()},
            ))
        else:
            missing.append("date")

        zn = find_zone(text)
        if zn:
            zone_text, zones, line, conf = zn
            evidences.append(Evidence(
                evidence_id=f"{base}-zone", source_type="pdf", source_ref=f"{name}#L{line + 1}",
                claim=f"Le document {name} porte sur la zone : {zone_text}.",
                confidence=conf, attributes={"kind": "estimate_zone", "text": zone_text, "zones": zones},
            ))
        elif doc_type != "invoice":  # une facture mecanique n'a pas de zone de carrosserie
            missing.append("zone")

        if missing:
            issues.append(PipelineIssue(state=ErrorState.EXTRACTION_FAILED, step="document_agent",
                                        message=f"Extraction partielle de {name} : champ(s) absent(s) {missing}.",
                                        source_ref=name))
    return evidences, issues
