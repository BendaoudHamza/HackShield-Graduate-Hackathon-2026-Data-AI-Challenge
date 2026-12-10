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
# "I don't know my number / other policy": the form and the chat send this value; the claim is filed
# without a policy and a claims handler finds it (same path as a number that is not in the list).
UNKNOWN_POLICY = "unknown"
# The client's short display number ("Contrat auto n° 1", api/i18n.py): typed alone ("1", "n° 1",
# "contrat 2") or inside a picked label ("Tous risques · Contrat auto n° 1", "Car policy no. 1").
_POLICY_NO_ALONE = re.compile(
    r"^\s*(?:(?:contrat|policy)(?:\s+(?:auto|car))?\s*)?(?:n\s*[°º]|no\.?|num[ée]ro|number|#)?\s*(\d{1,3})\s*[.!]?\s*$",
    re.IGNORECASE,
)
_POLICY_NO_IN = re.compile(r"(?:\bn\s*[°º]|\bno\.)\s*(\d{1,3})\b", re.IGNORECASE)
POLICY_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._/-]{0,39}")
POLICY_UNKNOWN_TERMS = (
    "connais pas",
    "sais pas",
    "pas mon numero",
    "autre contrat",
    "numero inconnu",
    "don t know",
    "dont know",
    "do not know",
    "not sure",
    "other policy",
    "another policy",
)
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


def _candidates(text: str, today: date, relative: bool = True) -> tuple[list[date], bool]:
    """Dates written in the text, and whether an impossible one (31/02) was seen.

    Numeric dates are read on the raw text (normalize_text turns hyphens into spaces), month
    names and relative words on the normalized text.
    """
    norm = _norm(text)
    found: list[date] = []
    impossible = False
    for term, days in RELATIVE_DAYS:
        if _has(norm, term):
            if relative:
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


def written_dates(text: str, reference: date, relative: bool) -> list[date]:
    """Every distinct date in a text; relative words ("hier") count only when `relative` is True.

    Used on voice transcripts, where "hier" can only be resolved if the recording date is known.
    """
    return _candidates(text, reference, relative)[0]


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
NUMBER_WORDS: dict[str, int] = {
    **dict.fromkeys(("zero",), 0),
    **dict.fromkeys(("un", "une", "one", "a", "an"), 1),
    **dict.fromkeys(("deux", "two"), 2),
    **dict.fromkeys(("trois", "three"), 3),
    **dict.fromkeys(("quatre", "four"), 4),
    **dict.fromkeys(("cinq", "five"), 5),
    **dict.fromkeys(("six",), 6),
    **dict.fromkeys(("sept", "seven"), 7),
    **dict.fromkeys(("huit", "eight"), 8),
    **dict.fromkeys(("neuf", "nine"), 9),
    **dict.fromkeys(("dix", "ten"), 10),
    **dict.fromkeys(("onze", "eleven"), 11),
    **dict.fromkeys(("douze", "twelve"), 12),
    **dict.fromkeys(("treize", "thirteen"), 13),
    **dict.fromkeys(("quatorze", "fourteen"), 14),
    **dict.fromkeys(("quinze", "fifteen"), 15),
    **dict.fromkeys(("seize", "sixteen"), 16),
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    **dict.fromkeys(("vingt", "vingts", "twenty"), 20),
    **dict.fromkeys(("trente", "thirty"), 30),
    **dict.fromkeys(("quarante", "forty"), 40),
    **dict.fromkeys(("cinquante", "fifty"), 50),
    **dict.fromkeys(("soixante", "sixty"), 60),
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    **dict.fromkeys(("cent", "cents", "hundred"), 100),
    **dict.fromkeys(("mille", "thousand"), 1000),
    **dict.fromkeys(("million", "millions"), 1_000_000),
}
_CONNECTORS = ("et", "and")
_WORD = re.compile(r"[^\W\d_]+")


def _words_value(words: list[str]) -> int | None:
    """Value of a run of number words ("mille deux cents" -> 1200, "quatre vingt" -> 80)."""
    values = [NUMBER_WORDS[w] for w in words if w not in _CONNECTORS]
    if not values or (len(values) == 1 and values[0] == 1):
        return None  # a lone "un" / "a" is an article, not an amount
    total = current = 0
    for i, v in enumerate(values):
        if v == 20 and i > 0 and values[i - 1] == 4 and current % 100 >= 4:  # quatre-vingt(s) = 80
            current += 76
        elif v == 100:
            current = max(current, 1) * 100
        elif v >= 1000:
            total += max(current, 1) * v
            current = 0
        else:
            current += v
    return total + current


def words_to_digits(text: str) -> str:
    """Write amounts spelled out in words as digits: "mille deux cents euros" -> "1200 euros".

    French and English number words; hyphens and "et" / "and" inside a number are allowed. Used on
    dictated and transcribed text, where a speech model may spell numbers out.
    """
    tokens = list(_WORD.finditer(text))
    out, last, i = [], 0, 0
    while i < len(tokens):
        j = i
        run: list[str] = []
        while j < len(tokens):
            word = normalize_text(tokens[j].group(0))
            gap = text[tokens[j - 1].end() : tokens[j].start()] if j > i else ""
            if j > i and not re.fullmatch(r"[\s-]*", gap):
                break
            if word in NUMBER_WORDS or (run and word in _CONNECTORS and j + 1 < len(tokens)):
                run.append(word)
                j += 1
            else:
                break
        while run and run[-1] in _CONNECTORS:
            run.pop()
            j -= 1
        value = _words_value(run) if run else None
        if value is None:
            i += 1
            continue
        out.append(text[last : tokens[i].start()])
        out.append(str(value))
        last = tokens[j - 1].end()
        i = j
    out.append(text[last:])
    return "".join(out)


def check_amount(value: float) -> Parsed:
    """Strictly positive and at most MAX_AMOUNT euros."""
    if not value > 0:
        return Parsed(error="amount_not_positive")
    if value > MAX_AMOUNT:
        return Parsed(error="amount_too_high")
    return Parsed(round(value, 2))


def parse_amount(text: str, require_currency: bool = False) -> Parsed:
    """One amount in euros: "1 200 €", "1200 euros", "1,200 EUR", "€1,200.50", "mille deux cents euros",
    or a bare "1200".

    A bare number counts only when `require_currency` is False (the chat's amount question) and it
    is the only number in the text. A number next to a currency sign wins over other numbers.
    """
    text = words_to_digits(text)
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


def is_policy_unknown(text: str) -> bool:
    """The client does not know their policy number, or has another policy ("je ne connais pas mon
    numéro / autre contrat", "I don't know my number", the option value itself)."""
    norm = _norm(text).strip(" .!")
    return norm == UNKNOWN_POLICY or any(_has(norm, term) for term in POLICY_UNKNOWN_TERMS)


def check_policy_text(value: str) -> str | None:
    """A policy number typed by the client that is not in the list, kept as typed when it looks like
    a number (letters, digits, spaces, . _ / -; up to 40 characters), else None."""
    value = value.strip()
    return value if POLICY_TEXT.fullmatch(value) else None


def parse_policy_id(text: str, known: list[str], numbers: dict[str, int] | None = None) -> Parsed:
    """A policy reference such as POL-SYN-AUTO-001 (case-insensitive), or the client's display number
    ("1", "n° 1", a picked "Tous risques · Contrat auto n° 1") when `numbers` maps the references to
    it. A reference that is not in the demo list is kept as typed, and "I don't know my number" gives
    UNKNOWN_POLICY: either way the claim can be sent and a claims handler checks the policy."""
    if is_policy_unknown(text):
        return Parsed(UNKNOWN_POLICY)
    by_upper = {k.upper(): k for k in known}
    hits = {re.sub(r"[\s_]+", "-", m.group(0)).upper() for m in _POLICY.finditer(text)}
    if not hits:
        by_number = {n: k for k, n in (numbers or {}).items() if k in known}
        m = _POLICY_NO_ALONE.match(text) or _POLICY_NO_IN.search(text)
        if m and int(m.group(1)) in by_number:
            return Parsed(by_number[int(m.group(1))])
        return Parsed(error="policy_unreadable")
    matches = {by_upper[h] for h in hits if h in by_upper}
    if len(matches) == 1:
        return Parsed(matches.pop())
    if not matches and len(hits) == 1:
        hit = hits.pop()
        several = "-POL-" in hit or any(k in hit for k in by_upper)  # "POL-A ou POL-B" reads as one
        if not several and (typed := check_policy_text(hit)):
            return Parsed(typed)
    return Parsed(error="policy_unknown")  # several numbers: which one?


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
