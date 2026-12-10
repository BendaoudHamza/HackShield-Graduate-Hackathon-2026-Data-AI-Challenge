"""Rule-based parsers for the chat assistant (FR + EN). Pure functions, `today` injectable.

Every parser returns a `Parsed`: a value, or an error key (a re-ask message in `texts`). Nothing is
guessed: a parser that finds no value, or more than one candidate, fails and the chat asks again
with an example. The same validators check the optional AI extraction (`extract.py`).
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from vericlaim.agents.document import MONTHS
from vericlaim.agents.document import parse_amount as parse_number
from vericlaim.lexicon import ZONE_TERMS, normalize_text

MAX_AGE_DAYS = 3 * 365  # an incident older than about three years is refused (likely a typo in the year)
MAX_AMOUNT = 1_000_000  # same upper bound as the form and /api/submit
INCIDENT_TYPES = ("collision", "glass", "theft", "mechanical_failure")  # same list as /api/submit

# Words that point to one incident type. Glass first so "pare-brise fissuré" is not read as a collision.
TYPE_TERMS: dict[str, tuple[str, ...]] = {
    "glass": (
        "bris de glace",
        "glace",
        "pare brise",
        "parebrise",
        "vitre",
        "vitres",
        "lunette arriere",
        "broken glass",
        "glass",
        "windshield",
        "windscreen",
        "window",
        "windows",
    ),
    "theft": (
        "vol",
        "vole",
        "volee",
        "voles",
        "volees",
        "cambriolage",
        "cambriole",
        "effraction",
        "theft",
        "stolen",
        "stole",
        "robbery",
        "break in",
    ),
    "mechanical_failure": (
        "panne",
        "panne mecanique",
        "mecanique",
        "ne demarre plus",
        "ne demarre pas",
        "boite de vitesses",
        "mechanical failure",
        "mechanical",
        "breakdown",
        "broke down",
        "broken down",
        "gearbox",
        "won t start",
        "wont start",
    ),
    "collision": (
        "collision",
        "accident",
        "accrochage",
        "accroche",
        "choc",
        "heurte",
        "heurtee",
        "percute",
        "percutee",
        "emboutie",
        "embouti",
        "carambolage",
        "impact",
        "crash",
        "crashed",
        "hit",
        "bumped",
        "rear ended",
        "fender bender",
    ),
}

# Damaged parts: the pipeline's zone list plus a few common parts. Chat only (the pipeline's
# lexicon is left untouched: parts never feed the decision, they are shown to the handler).
PART_TERMS: dict[str, tuple[str, ...]] = {
    **ZONE_TERMS,
    "headlight": ("headlight", "headlights", "phare", "phares", "optique"),
    "mirror": ("mirror", "wing mirror", "retroviseur", "retro"),
    "bonnet": ("bonnet", "hood", "capot"),
    "boot": ("boot", "trunk", "tailgate", "coffre", "hayon"),
    "wheel": ("wheel", "wheels", "tyre", "tire", "rim", "roue", "roues", "pneu", "pneus", "jante", "jantes"),
}
PART_TAGS = tuple(PART_TERMS)

YES = ("oui", "o", "yes", "y", "ouais", "ok", "d accord", "exact", "exactement", "correct", "c est ca", "yep")
NO = ("non", "n", "no", "nope", "pas du tout")
# Answers that skip an optional question (photos, quote, damaged parts).
SKIP = (
    "non",
    "no",
    "aucun",
    "aucune",
    "rien",
    "none",
    "nothing",
    "skip",
    "passer",
    "je passe",
    "pas de photo",
    "pas de photos",
    "sans photo",
    "no photo",
    "no photos",
    "pas de devis",
    "sans devis",
    "no quote",
    "c est tout",
    "cest tout",
    "that s all",
    "thats all",
    "done",
    "termine",
    "fini",
    "je ne sais pas",
    "je sais pas",
    "sais pas",
    "i don t know",
    "i dont know",
    "don t know",
    "dont know",
    "not sure",
    "plus tard",
    "later",
)

SKIP_FIRST = ("non", "no", "aucun", "aucune", "rien", "none", "nothing")

RELATIVE_DAYS = (  # longest first: "avant hier" must win over "hier"
    ("day before yesterday", 2),
    ("apres demain", -2),
    ("demain", -1),  # future: refused with the "in the future" message, not "unreadable"
    ("tomorrow", -1),
    ("avant hier", 2),
    ("aujourd hui", 0),
    ("aujourdhui", 0),
    ("today", 0),
    ("yesterday", 1),
    ("hier", 1),
)
_NUM_DATE = re.compile(
    r"\b(?:(?P<y1>\d{4})-(?P<m1>\d{1,2})-(?P<d1>\d{1,2})"
    r"|(?P<d2>\d{1,2})[/.-](?P<m2>\d{1,2})(?:[/.-](?P<y2>\d{4}|\d{2}))?)\b"
)
_ORD = r"(?:er|re|e|eme|st|nd|rd|th)?"
_NAME_DATE = re.compile(
    rf"\b(?:(?P<d3>\d{{1,2}}){_ORD}\s+(?:of\s+)?(?P<mn3>[a-z]{{3,9}})\.?(?:\s+(?P<y3>\d{{4}}))?"
    rf"|(?P<mn4>[a-z]{{3,9}})\.?\s+(?P<d4>\d{{1,2}}){_ORD}(?:,?\s+(?P<y4>\d{{4}}))?)\b"
)
_POLICY = re.compile(r"\bpol(?:[\s_-]+[a-z0-9]+)+\b", re.IGNORECASE)
_NUMBER = r"\d{1,3}(?:[   .,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_CURRENCY = r"€|eur(?:os?)?\b"
_AMOUNT = re.compile(
    rf"(?P<neg>-\s*)?(?:(?P<pre>{_CURRENCY})\s*)?(?P<num>{_NUMBER})(?:\s*(?P<post>{_CURRENCY}))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Parsed:
    """A parsed value, or an error key naming the re-ask message (never both)."""

    value: Any = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def _norm(text: str) -> str:
    """normalize_text plus apostrophes as spaces and collapsed whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"[’'`]", " ", normalize_text(text))).strip()


def _has(norm: str, term: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", norm) is not None


# dates -------------------------------------------------------------------------------------------
def _year(raw: str | None, day: int, month: int, today: date) -> int:
    """Written year (2-digit years are 20xx); without one, this year, or last year if that is ahead."""
    if raw:
        return int(raw) + (2000 if len(raw) == 2 else 0)
    try:
        return today.year if date(today.year, month, day) <= today else today.year - 1
    except ValueError:
        return today.year  # impossible day: date() below reports it


def _candidates(text: str, today: date) -> tuple[list[date], bool]:
    """Dates written in the text, and whether an impossible one (31/02) was seen.

    Numeric dates are read on the raw text (normalize_text turns hyphens into spaces), month
    names and relative words on the normalized text.
    """
    norm = _norm(text)
    found: list[date] = []
    impossible = False
    for term, days in RELATIVE_DAYS:
        if _has(norm, term):
            found.append(today - timedelta(days=days))
            norm = re.sub(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", " ", norm)
    for m in _NUM_DATE.finditer(text.lower()):
        g = m.groupdict()
        try:
            if g["y1"]:
                found.append(date(int(g["y1"]), int(g["m1"]), int(g["d1"])))
            else:
                day, month = int(g["d2"]), int(g["m2"])
                found.append(date(_year(g["y2"], day, month, today), month, day))
        except ValueError:
            impossible = True
    for m in _NAME_DATE.finditer(norm):
        g = m.groupdict()
        name, day, year = (g["mn3"], g["d3"], g["y3"]) if g["mn3"] else (g["mn4"], g["d4"], g["y4"])
        month = MONTHS.get(name)
        if month is None:
            continue
        try:
            found.append(date(_year(year, int(day), month, today), month, int(day)))
        except ValueError:
            impossible = True
    return sorted(set(found)), impossible


def check_date(value: date, today: date) -> Parsed:
    """Not in the future and not older than MAX_AGE_DAYS."""
    if value > today:
        return Parsed(error="date_future")
    if (today - value).days > MAX_AGE_DAYS:
        return Parsed(error="date_too_old")
    return Parsed(value)


def parse_date(text: str, today: date | None = None) -> Parsed:
    """One incident date: 14/10/2026, 14-10-2026, 2026-10-14, "14 octobre", "October 14", "hier"...

    Day first for numeric dates (European format). Several different dates are ambiguous and fail.
    """
    today = today or date.today()
    found, impossible = _candidates(text, today)
    if len(found) != 1:
        return Parsed(error="date_impossible" if impossible and not found else "date_unreadable")
    return check_date(found[0], today)


# amounts -----------------------------------------------------------------------------------------
def check_amount(value: float) -> Parsed:
    """Strictly positive and at most MAX_AMOUNT euros."""
    if not value > 0:
        return Parsed(error="amount_not_positive")
    if value > MAX_AMOUNT:
        return Parsed(error="amount_too_high")
    return Parsed(round(value, 2))


def parse_amount(text: str, require_currency: bool = False) -> Parsed:
    """One amount in euros: "1 200 €", "1200 euros", "1,200 EUR", "€1,200.50", or a bare "1200".

    A bare number counts only when `require_currency` is False (the chat's amount question) and it
    is the only number in the text. A number next to a currency sign wins over other numbers.
    """
    matches = list(_AMOUNT.finditer(text))
    tagged = [m for m in matches if m["pre"] or m["post"]]
    if len(tagged) == 1:
        pick = tagged[0]
    elif not tagged and len(matches) == 1 and not require_currency:
        pick = matches[0]
    else:
        return Parsed(error="amount_unreadable")
    value = parse_number(pick["num"])
    if value is None:
        return Parsed(error="amount_unreadable")
    return check_amount(-value if pick["neg"] else value)


# incident type, parts, policy, yes/no --------------------------------------------------------------
def incident_type_candidates(text: str) -> list[str]:
    """Incident types whose words appear in the text (the enum values themselves count too)."""
    norm = _norm(text)
    found = [t for t in INCIDENT_TYPES if _has(norm, t.replace("_", " "))]
    for kind, terms in TYPE_TERMS.items():
        if kind not in found and any(_has(norm, term) for term in terms):
            found.append(kind)
    return found


def parse_incident_type(text: str) -> Parsed:
    """Exactly one incident type; none or several fail (the chat then shows the four choices)."""
    found = incident_type_candidates(text)
    return Parsed(found[0]) if len(found) == 1 else Parsed(error="type_unknown")


def parse_parts(text: str) -> Parsed:
    """Damaged parts as tags (front, rear, bumper, door...), in PART_TERMS order; none found fails."""
    norm = _norm(text)
    tags = [tag for tag, terms in PART_TERMS.items() if any(_has(norm, t) for t in terms)]
    return Parsed(tags) if tags else Parsed(error="parts_unknown")


def check_parts(values: Any) -> list[str]:
    """Keep only known part tags, without duplicates (for edits and AI extraction)."""
    if not isinstance(values, list):
        return []
    return [tag for tag in PART_TAGS if tag in values]


def parse_policy_id(text: str, known: list[str]) -> Parsed:
    """A policy number such as POL-SYN-AUTO-001 that exists in the demo list (case-insensitive)."""
    by_upper = {k.upper(): k for k in known}
    hits = {re.sub(r"[\s_]+", "-", m.group(0)).upper() for m in _POLICY.finditer(text)}
    if not hits:
        return Parsed(error="policy_unreadable")
    matches = {by_upper[h] for h in hits if h in by_upper}
    if len(matches) != 1:
        return Parsed(error="policy_unknown")
    return Parsed(matches.pop())


def parse_yes_no(text: str) -> Parsed:
    """True for yes, False for no; anything else fails."""
    norm = _norm(text).strip(" .!")
    if norm in YES or norm.startswith("oui ") or norm.startswith("yes "):
        return Parsed(True)
    if norm in NO or norm.startswith("non ") or norm.startswith("no "):
        return Parsed(False)
    return Parsed(error="yes_no")


def is_skip(text: str) -> bool:
    """The client wants to skip an optional question ("pas de photo", "c'est tout", "je ne sais pas")."""
    norm = _norm(text).strip(" .!")
    first = norm.split(" ", 1)[0]
    return norm in SKIP or first in SKIP_FIRST or any(_has(norm, s) for s in SKIP if " " in s)
