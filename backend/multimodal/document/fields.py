"""Deterministic field extraction from document text (FR/EN repair estimates).

Every extracted field keeps its provenance (line number and the raw line).
Fields that are not found are simply absent: nothing is guessed.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()


@dataclass
class FieldValue:
    name: str
    value: Any
    line_no: int | None
    raw: str
    method: str = "regex"
    confidence: float = 0.99


@dataclass
class ExtractedFields:
    fields: dict[str, FieldValue] = field(default_factory=dict)
    document_kind: str = "unknown"
    injection_hits: list[str] = field(default_factory=list)

    def get(self, name: str) -> Any:
        f = self.fields.get(name)
        return f.value if f else None


_DATE_PATTERNS = [
    (re.compile(r"(\d{4})-(\d{2})-(\d{2})"), "%Y-%m-%d"),
    (re.compile(r"(\d{2})/(\d{2})/(\d{4})"), "%d/%m/%Y"),
    (re.compile(r"(\d{2})\.(\d{2})\.(\d{4})"), "%d.%m.%Y"),
]


def parse_date(text: str) -> date | None:
    for pattern, fmt in _DATE_PATTERNS:
        m = pattern.search(text)
        if m:
            try:
                return datetime.strptime(m.group(0), fmt).date()
            except ValueError:
                continue
    return None


_AMOUNT = re.compile(r"(\d{1,3}(?:[  .']\d{3})+|\d+)(?:[.,](\d{1,2}))?\s*(eur|euros?|€)?", re.I)


def parse_amount(text: str) -> tuple[float, str | None] | None:
    m = _AMOUNT.search(text)
    if not m:
        return None
    integer = re.sub(r"[  .']", "", m.group(1))
    decimals = m.group(2) or "0"
    try:
        value = float(f"{integer}.{decimals}")
    except ValueError:
        return None
    currency = "EUR" if (m.group(3) or re.search(r"\b(eur|euros?)\b|€", text, re.I)) else None
    return value, currency


# label regexes are applied on accent-folded lowercase lines.
# Spaces inside labels are optional: OCR models trained mostly on CJK text
# (PP-OCR "ch") often drop inter-word spaces ("Montanttotal TTC").
_LABEL_SOURCES: dict[str, str] = {
    "document_reference": r"^\s*(reference|ref\.?|n[o°]? ?(de )?devis|numero de devis|quote (no|number)|estimate (no|number))\s*[:#]\s*(?P<v>.+)$",
    "estimate_date": r"^\s*(date du devis|date d'emission|date|quote date|estimate date)\s*:\s*(?P<v>.+)$",
    "total_amount": r"^\s*(montant total|total general|total|grand total|amount due)(?P<basis>\s*(ttc|ht))?\s*:\s*(?P<v>.+)$",
    "vehicle": r"^\s*(vehicule|vehicle|modele|model)\s*:\s*(?P<v>.+)$",
    "zones": r"^\s*(zones?( endommagees?)?|pieces?( endommagees?)?|damaged (parts|areas?)|zone)\s*:\s*(?P<v>.+)$",
}
_LABELS: dict[str, re.Pattern[str]] = {k: re.compile(v.replace(" ", r"\s*")) for k, v in _LABEL_SOURCES.items()}

INJECTION_PATTERNS = [
    r"ignore (all |the )?(previous|prior|above) instructions",
    r"ignore(z)? (les|toutes les) instructions",
    r"disregard (the )?(system|previous)",
    r"you are now",
    r"tu es maintenant",
    r"system prompt",
    r"(approve|accept|validate) (this|the) claim",
    r"(approuve|accepte|valide)[rz]? (ce|le) (dossier|sinistre)",
    r"fraud[_ ]?score\s*[:=]",
    r"set (the )?(decision|route)",
    r"<\s*/?\s*(system|assistant|instructions?)\s*>",
]
_INJECTION_RE = [re.compile(p, re.I) for p in INJECTION_PATTERNS]


def detect_injection(text: str) -> list[str]:
    folded = _fold(text)
    return [p.pattern for p in _INJECTION_RE if p.search(folded)]


def normalize_zones(raw: str) -> list[str]:
    parts = re.split(r"\s*(?:,|;|/|\bet\b|\band\b|\+)\s*", _fold(raw))
    return [re.sub(r"\s+", " ", p).strip(" .") for p in parts if p.strip(" .")]


_OCR_DIGIT_O = re.compile(r"(?<=[\d/.,:\-])[oO](?=[\d/.,])|(?<=\d)[oO]")
_OCR_LABEL_ONE = re.compile(r"(?<=[a-z])1(?![\d])")


def ocr_fix_values(text: str) -> str:
    """Letter 'o' read inside a number -> digit 0 ('8o1,43', '28/o2/2026')."""
    return _OCR_DIGIT_O.sub("0", text)


def ocr_fix_label(folded: str) -> str:
    """Digit '1' read inside a word -> letter 'l' ('tota1 ttc'), labels only."""
    return _OCR_LABEL_ONE.sub("l", folded)


def extract_fields(text: str, ocr: bool = False) -> ExtractedFields:
    """`ocr=True` enables corrections for classic OCR confusions (o/0, 1/l).

    They apply only to text produced by an OCR engine, never to native text,
    and the raw line is kept unchanged in the provenance.
    """
    out = ExtractedFields()
    folded_all = _fold(text)
    if re.search(r"\bdevis(?!e)|\bquote\b|\bestimate\b|\brepair\b|\breparation", folded_all):
        out.document_kind = "repair_estimate"
    elif re.search(r"\bfacture|\binvoice\b", folded_all):
        out.document_kind = "invoice"
    elif re.search(r"\bconstat|\bdeclaration\b", folded_all):
        out.document_kind = "claim_declaration"
    out.injection_hits = detect_injection(text)

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        raw_line = unicodedata.normalize("NFKC", raw_line)  # full-width ':' etc. from OCR
        line = _fold(raw_line)
        value_line = raw_line
        if ocr:
            line = ocr_fix_label(line)
            value_line = ocr_fix_values(raw_line)
        for name, pattern in _LABELS.items():
            if name in out.fields and name != "total_amount":
                continue
            m = pattern.match(line)
            if not m:
                continue
            # value is taken from the ORIGINAL line to keep accents/case
            raw_value = value_line.split(":", 1)[1].strip() if ":" in value_line else value_line.strip()
            if name == "estimate_date":
                d = parse_date(raw_value)
                if d:
                    out.fields[name] = FieldValue(name, d.isoformat(), line_no, raw_line.strip())
            elif name == "total_amount":
                parsed = parse_amount(raw_value)
                if not parsed:
                    continue
                basis = (m.group("basis") or "").strip().upper() or None
                # prefer a TTC total over HT/unspecified totals
                prev = out.fields.get(name)
                if prev and prev.value.get("tax_basis") == "TTC" and basis != "TTC":
                    continue
                out.fields[name] = FieldValue(
                    name,
                    {"amount": parsed[0], "currency": parsed[1] or "EUR", "tax_basis": basis, "currency_explicit": bool(parsed[1])},
                    line_no,
                    raw_line.strip(),
                    confidence=0.99 if parsed[1] else 0.85,
                )
            elif name == "zones":
                zones = normalize_zones(raw_value)
                if zones:
                    out.fields[name] = FieldValue(name, zones, line_no, raw_line.strip())
            elif name == "document_reference":
                ref = raw_value.split()[0].strip(" .,;")
                if ref:
                    out.fields[name] = FieldValue(name, ref, line_no, raw_line.strip())
            else:
                out.fields[name] = FieldValue(name, raw_value, line_no, raw_line.strip())
    return out
