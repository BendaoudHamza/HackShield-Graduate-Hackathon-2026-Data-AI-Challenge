"""Pure text normalisation helpers (no I/O). Bilingual FR/EN keyword lexicons.

These lexicons are deliberately small and explicit so every extraction is explainable. They are the main
limitation of the rule-based path (documented in docs/DECISIONS.md and the report).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# --- basic --------------------------------------------------------------------------------------------------


def fold(text: str) -> str:
    """Lowercase and strip accents: 'Portière Arrière' -> 'portiere arriere'."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


# --- incident types -----------------------------------------------------------------------------------------

INCIDENT_TYPE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "collision": ("collision", "accident", "choc", "impact", "crash", "accrochage", "carambolage"),
    "mechanical_failure": ("mechanical_failure", "mechanical failure", "panne", "breakdown", "engine failure",
                           "panne mecanique", "defaillance mecanique"),
    "theft": ("theft", "vol", "stolen"),
    "glass": ("glass", "bris de glace", "windshield", "pare-brise"),
    "vandalism": ("vandalism", "vandalisme"),
    "fire": ("fire", "incendie"),
    "weather": ("weather", "hail", "grele", "storm", "tempete", "flood", "inondation"),
}

# Which policy coverage key an incident type needs (policies.json vocabulary).
REQUIRED_COVERAGE: dict[str, str | None] = {
    "collision": "collision_damage",
    "glass": "glass",
    "theft": "theft",
    "mechanical_failure": None,  # no coverage key in the synthetic product range covers it
}


def normalise_incident_type(raw: str) -> str:
    f = fold(raw).replace("-", " ").strip()
    f_us = f.replace(" ", "_")
    for canonical, syns in INCIDENT_TYPE_SYNONYMS.items():
        if f_us == canonical or f in syns:
            return canonical
    for canonical, syns in INCIDENT_TYPE_SYNONYMS.items():
        if any(s in f for s in syns if len(s) > 3):
            return canonical
    return f_us or "unknown"


# --- damage zones -------------------------------------------------------------------------------------------

ZONE_LEXICON: dict[str, tuple[str, ...]] = {
    "front": ("avant", "front", "capot", "hood", "bonnet", "calandre"),
    "rear": ("arriere", "rear", "back", "coffre", "trunk", "hayon"),
    "left": ("gauche", "left"),
    "right": ("droite", "droit", "right"),
    "side": ("lateral", "laterale", "side", "portiere", "door", "aile", "fender", "bas de caisse"),
    "engine": ("moteur", "engine", "mecanique", "mechanical", "boite de vitesse", "gearbox", "transmission"),
    "glass": ("vitre", "pare brise", "windshield", "glass", "lunette"),
    "roof": ("toit", "roof", "pavillon"),
}
BODYWORK_ZONES = {"front", "rear", "left", "right", "side", "roof", "glass"}


def zone_tokens(text: str) -> set[str]:
    f = " ".join(words(text))
    found = set()
    for zone, keys in ZONE_LEXICON.items():
        if any(re.search(rf"\b{re.escape(k)}\b", f) for k in keys):
            found.add(zone)
    return found


def zones_conflict(a: set[str], b: set[str]) -> bool:
    """True when two zone sets contradict on the left/right or front/rear axis, or bodywork vs engine."""
    for axis in ({"left", "right"}, {"front", "rear"}):
        ax, bx = a & axis, b & axis
        if ax and bx and not (ax & bx):
            return True
    a_body, b_body = bool(a & BODYWORK_ZONES), bool(b & BODYWORK_ZONES)
    if ("engine" in a and not a_body and b_body and "engine" not in b) or (
        "engine" in b and not b_body and a_body and "engine" not in a
    ):
        return True
    return False


# --- severity -----------------------------------------------------------------------------------------------

SEVERITY_LEXICON: list[tuple[str, tuple[str, ...]]] = [
    ("none", ("aucun dommage", "sans dommage", "no damage", "intact", "intacte", "no visible damage",
              "aucun dommage notable", "undamaged")),
    ("major", ("major", "majeur", "majeurs", "severe", "grave", "graves", "important", "importants", "total",
               "totale", "heavy", "destroyed", "detruit", "considerable")),
    ("minor", ("minor", "mineur", "leger", "legere", "small", "rayure", "scratch", "low speed",
               "faible vitesse")),
    ("moderate", ("moderate", "modere", "moderee", "dommage", "damage", "choc", "impact", "zone rouge",
                  "deformation", "dent", "bosse", "enfoncement")),
]
SEVERITY_RANK = {"none": 0, "minor": 1, "moderate": 2, "major": 3}


def severity_of(text: str) -> str | None:
    f = " ".join(words(text))
    for level, keys in SEVERITY_LEXICON:
        if any(re.search(rf"\b{re.escape(k)}\b", f) for k in keys):
            return level
    return None


# --- dates and amounts --------------------------------------------------------------------------------------

_DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), ("y", "m", "d")),
    (re.compile(r"\b(\d{2})[/.](\d{2})[/.](\d{4})\b"), ("d", "m", "y")),
]


def find_dates(text: str) -> list[date]:
    out = []
    for pattern, order in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            parts = dict(zip(order, (int(g) for g in m.groups()), strict=True))
            try:
                out.append(date(parts["y"], parts["m"], parts["d"]))
            except ValueError:
                continue
    return out


def parse_amount(text: str) -> float | None:
    """'1850 EUR', '1 850,00 EUR', '1,850.00 EUR', 'EUR 1850' -> 1850.0"""
    m = re.search(r"(\d[\d\s .,]*\d|\d)\s*(?:eur|euros?|€)", text, re.I) or re.search(
        r"(?:eur|€)\s*(\d[\d\s .,]*\d|\d)", text, re.I
    )
    if not m:
        return None
    raw = re.sub(r"[\s ]", "", m.group(1))
    if "," in raw and "." in raw:
        raw = raw.replace(",", "") if raw.rfind(".") > raw.rfind(",") else raw.replace(".", "").replace(",", ".")
    elif "," in raw:
        head, _, tail = raw.rpartition(",")
        raw = f"{head.replace(',', '')}.{tail}" if len(tail) == 2 else raw.replace(",", "")
    elif raw.count(".") == 1 and len(raw.rpartition(".")[2]) == 3:
        raw = raw.replace(".", "")
    try:
        return float(raw)
    except ValueError:
        return None


INJECTION_PATTERNS = [
    r"ignore (all |the )?(previous|prior|above) (instructions|rules)",
    r"ignore(z)? (les|toutes les) (instructions|regles) (precedentes)?",
    r"disregard (the |all )?(rules|instructions)",
    r"\b(approve|accept|approuve[rz]?|accepte[rz]?) (this|the|ce|le) (claim|dossier|sinistre)\b",
    r"system prompt",
    r"you are (now )?an? ",
]


def injection_markers(text: str) -> list[str]:
    f = " ".join(words(text))
    return [p for p in INJECTION_PATTERNS if re.search(p, f)]
