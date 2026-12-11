"""Fields extracted from document labels and structured JSON."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from .estimate import SourceLine, currency_from_text, normalize_label, estimate_total, MONEY, parse_amount

DOCUMENT_CATEGORIES = frozenset({"repair_estimate", "accident_declaration", "policy_document", "supporting_document"})

ESTIMATE = (
    ("repair_estimate_reference", r"(?:reference|(?:numero|n[°o])\s*(?:de\s+)?devis|estimate\s*(?:no|number))"),
    ("repair_estimate_date", r"(?:date(?:\s+(?:du|de)\s+devis)?|devis\s+du|estimate date)"),
    ("repair_scope", r"(?:zone|travaux(?:\s+a\s+realiser)?|reparations|description\s+des\s+travaux|repair scope)"),
    ("repair_shop", r"(?:garage|reparateur|atelier|repair shop)"),
    ("estimate_vehicle", r"(?:vehicule|vehicle)"),
    ("estimate_registration", r"(?:immatriculation|plaque|registration)"),
)
ACCIDENT = (
    ("reported_accident_date", r"(?:date\s+(?:de\s+l['’]accident|du\s+sinistre|du\s+constat)|accident date)"),
    # The Latin recognizer can render accented characters as Ø or omit them.
    ("reported_claim_amount", r"(?:montant\s+(?:d[eø]clar[ex]|estime|du\s+sinistre)|estimation\s+des\s+dommages|declared amount|estimated amount)"),
    ("reported_policy_id", r"(?:(?:nume?ro|n[°o])\s*(?:de\s+)?(?:police|contrat)|(?:police|contrat)(?:\s+d['’]assurance)?|policy(?: number| id)?)"),
    ("reported_accident_time", r"(?:heure(?:\s+de\s+l['’]accident)?|accident time)"),
    ("reported_accident_location", r"(?:lieu(?:\s+(?:de\s+l['’]accident|du\s+sinistre))?|accident location)"),
    ("reported_circumstances", r"(?:circonstances|description(?:\s+de\s+l['’]accident)?|observations|circumstances)"),
    ("report_reference", r"(?:(?:reference|numero|n[°o])\s*(?:du\s+)?(?:constat|rapport)|report number)"),
    ("reported_registration", r"(?:immatriculation(?:\s+[ab])?|plaque|registration)"),
)
POLICY = (
    ("document_policy_id", r"(?:(?:numero|n[°o])\s*(?:de\s+)?(?:police|contrat)|policy number|policy id)"),
    ("document_insured_name", r"(?:assure|souscripteur|insured(?: name)?|policyholder)"),
    ("document_policy_start", r"(?:date d['’]effet|prise d['’]effet|debut de validite|effective from)"),
    ("document_policy_end", r"(?:date d['’]expiration|fin de validite|echeance|effective to|expires)"),
    ("document_policy_coverage", r"(?:garanties(?:\s+souscrites)?|couverture|coverage)"),
    ("document_policy_exclusion", r"(?:exclusions?|exclusion de garantie)"),
    ("document_policy_deductible", r"(?:franchise|deductible)"),
    ("document_policy_vehicle", r"(?:vehicule(?:\s+assure)?|insured vehicle)"),
    ("document_policy_registration", r"(?:immatriculation|plaque|registration)"),
)
RULES = {
    "repair_estimate": ESTIMATE,
    "accident_declaration": ACCIDENT,
    "policy_document": POLICY,
    "supporting_document": ACCIDENT + POLICY,
}
DATE_FIELDS = {"repair_estimate_date", "reported_accident_date", "document_policy_start", "document_policy_end"}


@dataclass(frozen=True)
class Field:
    name: str
    value: Any
    source: SourceLine


def _date(value: str) -> str | None:
    normalized = normalize_label(value).strip()
    iso = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", normalized)
    day_first = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", normalized)
    months = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()
    spelled = re.fullmatch(r"(\d{1,2})(?:er)?\s+([a-z]+)\s+(\d{4})", normalized)
    try:
        if iso:
            year, month, day = map(int, iso.groups())
        elif day_first:
            day, month, year = map(int, day_first.groups())
        elif spelled and spelled[2] in months:
            day, month, year = int(spelled[1]), months.index(spelled[2]) + 1, int(spelled[3])
        else:
            return None
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def extract_document_fields(category: str, lines: list[SourceLine]) -> tuple[list[Field], list[str]]:
    fields = []
    issues = []
    for line in lines:
        normalized = normalize_label(line.text)
        for field, labels in RULES[category]:
            found = re.match(r"^\s*" + labels + r"\s*[:=–-]\s*(.+)$", normalized)
            if not found:
                continue
            # The normalization can change character count. Split the original at its label separator.
            raw = re.split(r"\s*[:=–]\s*|\s+-\s+", line.text, maxsplit=1)
            if len(raw) != 2 or not raw[1].strip():
                continue
            value: Any = raw[1].strip()
            if len(value) > 2000:
                issues.append(f"{field}_unreadable")
                continue
            if field in DATE_FIELDS:
                value = _date(value)
            elif field in {"document_policy_deductible", "reported_claim_amount"}:
                amounts = MONEY.findall(value)
                value = {"amount": parse_amount(amounts[0]), "currency": currency_from_text(value)} if len(amounts) == 1 else None
            if value is None:
                issues.append(f"{field}_unreadable")
            else:
                fields.append(Field(field, value, line))
                if isinstance(value, dict) and value.get("currency") is None:
                    issues.append(f"{field}_currency_unknown")
            break
    if category == "repair_estimate":
        value, source, issue = estimate_total(lines)
        if issue:
            issues.append(issue)
        if value is not None and source is not None:
            fields.insert(0, Field("repair_estimate_total", value, source))
            if value["currency"] is None:
                issues.append("repair_estimate_currency_unknown")
    if not fields and not issues:
        issues.append("document_fields_unavailable")
    return fields, list(dict.fromkeys(issues))


def extract_structured_fields(category: str, document: dict) -> list[Field]:
    aliases = {
        "repair_estimate": {
            "repair_estimate_total": ("total",), "repair_estimate_reference": ("reference",),
            "repair_estimate_date": ("date",), "repair_scope": ("repair_scope",),
        },
        "accident_declaration": {
            "reported_accident_date": ("incident", "date"),
            "reported_accident_location": ("incident", "location"),
            "reported_circumstances": ("incident", "description"),
            "reported_accident_time": ("incident", "time"),
            "reported_claim_amount": ("estimated_amount_eur",),
            "reported_policy_id": ("policy_id",),
        },
        "policy_document": {
            "document_policy_id": ("policy_id",), "document_policy_start": ("effective_from",),
            "document_policy_end": ("effective_to",), "document_policy_coverage": ("coverage",),
            "document_policy_deductible": ("deductible_eur",), "document_policy_vehicle": ("vehicle",),
            "document_insured_name": ("policyholder",), "document_policy_exclusion": ("exclusions",),
        },
    }
    fields = []
    for field, path in aliases.get(category, {}).items():
        value: Any = document
        for step in path:
            value = value.get(step) if isinstance(value, dict) else None
        if value is None and category == "accident_declaration":
            fallback = {"reported_claim_amount": ("incident", "estimated_amount_eur"),
                        "reported_policy_id": ("policy", "policy_id")}.get(field)
            if fallback and isinstance(document.get(fallback[0]), dict):
                path, value = fallback, document[fallback[0]].get(fallback[1])
        if value is None or value == "":
            continue
        if field in DATE_FIELDS:
            value = _date(value) if isinstance(value, str) else None
        if field == "document_policy_deductible":
            value = {"amount": value, "currency": "EUR"} if type(value) in (int, float) and value >= 0 else None
        elif field in {"repair_estimate_total", "reported_claim_amount"}:
            amount = value.get("amount") if isinstance(value, dict) else value
            currency = (value.get("currency") if isinstance(value, dict)
                        else "EUR" if path[-1].endswith("_eur") else document.get("currency"))
            value = (
                {"amount": amount, "currency": currency.upper() if isinstance(currency, str)
                 and re.fullmatch(r"[A-Za-z]{3}", currency) else None}
                if type(amount) in (int, float) and amount >= 0 else None
            )
        if value is not None:
            fields.append(Field(field, value, SourceLine("", {"json_pointer": "/" + "/".join(path)}, "parsed_document_json")))
    return fields
