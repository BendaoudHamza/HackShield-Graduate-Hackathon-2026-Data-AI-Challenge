from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
import re
import unicodedata

from pypdf import PdfReader
from pypdf.errors import PdfReadError

AMOUNT = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?\s*(?:EUR\b|€)"
DATE = r"(?:\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})"
TOTAL_LABEL = r"(?:montant total(?: ttc)?|total a payer|grand total|total ttc|total)"
DATE_LABEL = r"(?:date du devis|issue date|date d.emission)"
AREA_LABEL = r"(?:zone|repair area|damage area|zone de reparation)"
OTHER_MONEY = r"\b(?:sub[ -]?total|sous[ -]?total|tax(?:e|es)?|tva|deposit|acompte|ht)\b"
DENIAL = r"\b(?:no collision|without (?:an? )?collision|denies (?:an? )?collision|pas de collision|sans collision)\b"
MAINTENANCE = r"\b(?:routine maintenance|oil change|scheduled service|entretien courant|vidange)\b"
OTHER_DATE = r"\b(?:due|expiry|expires?|echeance|expiration|valid until)\b"


def normalize(value):
    return "".join(char for char in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(char))


@dataclass(frozen=True)
class Line:
    page: int
    number: int
    text: str


@dataclass(frozen=True)
class Fact:
    value: Decimal | date | str
    line: Line
    method: str = "python"


@dataclass
class Estimate:
    filename: str
    lines: list[Line] = field(default_factory=list)
    facts: dict[str, Fact] = field(default_factory=dict)
    issues: dict[str, str] = field(default_factory=dict)


def parse_value(kind, value):
    value = value.strip()
    if kind == "total" and re.fullmatch(AMOUNT, value, re.I):
        digits = re.sub(r"\s|EUR|€", "", value, flags=re.I)
        amount = Decimal(digits.replace(",", "."))
        return amount if amount <= Decimal("1000000000") else None
    if kind == "issue_date" and re.fullmatch(DATE, value):
        try:
            return datetime.strptime(value, "%d/%m/%Y").date() if "/" in value else date.fromisoformat(value)
        except ValueError:
            return None
    return None


def extract(content, filename):
    estimate = Estimate(filename)
    try:
        if filename.lower().endswith(".pdf"):
            reader = PdfReader(BytesIO(content))
            if reader.is_encrypted or len(reader.pages) > 10:
                raise ValueError("Unreadable or oversized PDF")
            pages = [page.extract_text() or "" for page in reader.pages]
        else:
            pages = [content.decode("utf-8-sig")]
        estimate.lines = [Line(page, number, text.strip()) for page, body in enumerate(pages, 1)
                          for number, text in enumerate(body.splitlines(), 1) if text.strip()]
        if not estimate.lines or sum(len(line.text) for line in estimate.lines) > 60_000:
            raise ValueError("No readable text or document too long")
    except (UnicodeError, PdfReadError, ValueError, OSError):
        estimate.issues["estimate_unreadable"] = "The estimate has no usable selectable text."
        return estimate

    specs = {"total": (TOTAL_LABEL, AMOUNT, OTHER_MONEY), "issue_date": (DATE_LABEL, DATE, OTHER_DATE)}
    for kind, (label, pattern, other) in specs.items():
        candidates = []
        for line in estimate.lines:
            text = normalize(line.text)
            match = re.fullmatch(rf"\s*{label}\s*[:=|]?\s*({pattern})\s*", text, re.I)
            if match and not re.search(other, text):
                value = parse_value(kind, match[1])
                if value is not None:
                    candidates.append(Fact(value, line))
        if len({fact.value for fact in candidates}) > 1:
            estimate.issues[f"{kind}_ambiguous"] = f"Conflicting estimate {kind.replace('_', ' ')} values."
        elif candidates:
            estimate.facts[kind] = candidates[0]
        else:
            estimate.issues[f"{kind}_missing"] = f"No verifiable estimate {kind.replace('_', ' ')} was found."
    areas = [Fact(match[1], line) for line in estimate.lines
             if (match := re.fullmatch(rf"{AREA_LABEL}\s*[:=|]\s*(.+)", normalize(line.text)))]
    if areas:
        estimate.facts["repair_area"] = areas[0]
    for line in estimate.lines:
        if re.search(DENIAL + "|" + MAINTENANCE, normalize(line.text)):
            estimate.facts["collision_context"] = Fact(line.text, line)
            break
    return estimate
