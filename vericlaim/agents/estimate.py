"""Deterministic parsing of repair-estimate text (labelled fields).

Labels come from the repo's synthetic estimate (``data/sample-claim/repair-estimate.txt``
and the PDFs in ``team-vericlaim``'s ``data/team-fixtures/``, which have the same text):

    DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION
    Reference: DEV-001
    Vehicule: modele fictif VC-01
    Zone: aile avant gauche et portiere avant gauche
    Montant total TTC: 1850 EUR
    Date du devis: 2026-11-18

Parsing tolerates case, accents, extra spaces and ``:``/``-`` separators. Every
occurrence of a label is returned, so a document stating two different totals
keeps both; resolving that is the consistency auditor's job.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

_SEP = r"[ \t]*[:\-][ \t]*"  # never crosses a line break
_TITLE = re.compile(r"\bdevis\b|\brepair\s+estimate\b", re.IGNORECASE)
_LABELS: dict[str, re.Pattern[str]] = {
    "amount": re.compile(rf"^[ \t]*montant\s+total\s+ttc{_SEP}(?P<value>.+?)[ \t]*$", re.IGNORECASE | re.MULTILINE),
    "date": re.compile(rf"^[ \t]*date\s+du\s+devis{_SEP}(?P<value>.+?)[ \t]*$", re.IGNORECASE | re.MULTILINE),
    "zones": re.compile(rf"^[ \t]*zones?{_SEP}(?P<value>.+?)[ \t]*$", re.IGNORECASE | re.MULTILINE),
    "reference": re.compile(rf"^[ \t]*reference{_SEP}(?P<value>.+?)[ \t]*$", re.IGNORECASE | re.MULTILINE),
    "vehicle": re.compile(rf"^[ \t]*vehicule{_SEP}(?P<value>.+?)[ \t]*$", re.IGNORECASE | re.MULTILINE),
}
# Label text as printed in the estimate, used in source references.
LABEL_TEXT = {"amount": "Montant total TTC", "date": "Date du devis", "zones": "Zone",
              "reference": "Reference", "vehicle": "Vehicule"}
REQUIRED_FIELDS = ("amount", "date", "zones")

_AMOUNT = re.compile(r"^(?P<number>\d[\d\s  .,]*?)\s*(?:EUR|€|euros?)?$", re.IGNORECASE)
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_FR_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_ZONE_SPLIT = re.compile(r"\s*(?:,|;|\bet\b)\s*", re.IGNORECASE)


@dataclass
class FieldValue:
    raw: str  # text after the label, as written
    value: Any = None  # parsed value; None when parsing failed
    error: str | None = None


@dataclass
class EstimateFields:
    is_estimate: bool
    title_found: bool
    fields: dict[str, list[FieldValue]] = field(default_factory=dict)


def _fold(text: str) -> str:
    """Strip accents so 'Véhicule' and 'Vehicule' match the same label."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def parse_amount(raw: str) -> float:
    match = _AMOUNT.match(raw.strip())
    if not match:
        raise ValueError(f"'{raw}' is not an amount in EUR")
    number = re.sub(r"[\s  ]", "", match["number"])
    if "," in number and "." in number:  # 1.850,00 -> thousands '.', decimal ','
        number = number.replace(".", "").replace(",", ".")
    elif "," in number:  # 1850,50
        number = number.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", number):  # 1.850 -> thousands separator
        number = number.replace(".", "")
    try:
        return float(number)
    except ValueError:
        raise ValueError(f"'{raw}' is not an amount in EUR") from None


def parse_date(raw: str) -> dt.date:
    text = raw.strip().rstrip(".")
    if m := _ISO_DATE.match(text):
        year, month, day = m.groups()
    elif m := _FR_DATE.match(text):  # French convention: day first
        day, month, year = m.groups()
    else:
        raise ValueError(f"'{raw}' is not a date (expected YYYY-MM-DD or DD/MM/YYYY)")
    try:
        return dt.date(int(year), int(month), int(day))
    except ValueError as exc:
        raise ValueError(f"'{raw}' is not a valid calendar date: {exc}") from None


def parse_zones(raw: str) -> list[str]:
    zones = [z.strip(" .") for z in _ZONE_SPLIT.split(raw) if z.strip(" .")]
    if not zones:
        raise ValueError(f"'{raw}' does not name any zone")
    return zones


_PARSERS = {"amount": parse_amount, "date": parse_date, "zones": parse_zones}


def parse_estimate(text: str) -> EstimateFields:
    """Find every labelled field in ``text``; parse amounts, dates and zones."""
    folded = _fold(text)
    found: dict[str, list[FieldValue]] = {}
    for name, pattern in _LABELS.items():
        values: list[FieldValue] = []
        for match in pattern.finditer(folded):
            raw = match["value"].strip()
            if any(v.raw == raw for v in values):
                continue  # same value repeated: one fact
            parser = _PARSERS.get(name)
            if parser is None:
                values.append(FieldValue(raw=raw, value=raw))
                continue
            try:
                values.append(FieldValue(raw=raw, value=parser(raw)))
            except ValueError as exc:
                values.append(FieldValue(raw=raw, error=str(exc)))
        if values:
            found[name] = values
    title_found = bool(_TITLE.search(folded))
    has_estimate_label = any(name in found for name in ("amount", "date"))
    return EstimateFields(is_estimate=title_found or has_estimate_label, title_found=title_found, fields=found)
