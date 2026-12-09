"""Utilitaires texte bilingues FR/EN (les donnees du depot melangent les deux langues)."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime


def normalize(text: str) -> str:
    """Minuscules, sans accents, espaces simples."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower()).strip()


def slug(text: str) -> str:
    """Identifiant compatible avec le motif ^ev-[a-z0-9-]+$."""
    s = re.sub(r"[^a-z0-9]+", "-", normalize(text)).strip("-")
    return s or "x"


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value[:10], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


# --------------------------------------------------------------------------- zones du vehicule

_SIDE_WORDS = {
    "left": ["gauche", "left"],
    "right": ["droite", "droit", "right"],
    "rear": ["arriere", "rear", "back", "coffre", "trunk"],
    "front": ["avant", "front", "capot", "hood", "pare-chocs avant"],
}
_LATERAL_WORDS = ["lateral", "laterale", "side", "cote", "portiere", "door"]
# pieces propres a une face (et non a un cote)
_FRONT_PARTS = ["pare-chocs", "bumper", "capot", "hood", "calandre", "grille", "phare", "headlight", "bouclier"]
_REAR_PARTS = ["pare-chocs", "bumper", "coffre", "trunk", "boot", "hayon", "tailgate", "feux", "tail light",
               "bouclier"]


def extract_zones(text: str) -> set[str]:
    """Retourne des zones canoniques parmi {left, right, front, rear, side}.

    Regle : une piece laterale (porte, aile) qualifiee de gauche/droite appartient
    au cote correspondant, meme si elle est dite 'avant' (ex. portiere avant gauche).
    'side' signifie un cote non precise (compatible avec left et right).
    """
    t = normalize(text)
    zones: set[str] = set()
    has_left = any(re.search(rf"\b{w}\b", t) for w in _SIDE_WORDS["left"])
    has_right = any(re.search(rf"\b{w}\b", t) for w in _SIDE_WORDS["right"])
    if has_left:
        zones.add("left")
    if has_right:
        zones.add("right")
    has_front = any(re.search(rf"\b{w}\b", t) for w in _SIDE_WORDS["front"])
    has_rear = any(re.search(rf"\b{w}\b", t) for w in _SIDE_WORDS["rear"])
    if not (has_left or has_right):
        if any(w in t for w in _LATERAL_WORDS):
            zones.add("side")
        if has_front:
            zones.add("front")
        if has_rear:
            zones.add("rear")
    else:
        # cote precise : "avant"/"arriere" qualifient alors la piece laterale
        # (portiere avant gauche, left rear door = cote gauche). Regle symetrique.
        # Seule une piece propre a la face avant/arriere ajoute cette zone.
        if has_front and any(w in t for w in _FRONT_PARTS):
            zones.add("front")
        if has_rear and any(w in t for w in _REAR_PARTS):
            zones.add("rear")
    return zones


def view_zones(view: str | None) -> set[str]:
    """Zones couvertes par une vue de photo declaree ("front_left", "arriere droite", "left"...).

    Contrairement a extract_zones (qui decrit une piece), une vue de trois-quarts montre
    reellement deux faces : "front_left" -> {front, left}.
    """
    if not view:
        return set()
    t = normalize(re.sub(r"[_\-/]+", " ", view))
    return {z for z, words in _SIDE_WORDS.items()
            if any(re.search(rf"\b{re.escape(w)}\b", t) for w in words if " " not in w and "-" not in w)}


def zones_compatible(a: set[str], b: set[str]) -> bool:
    """Vrai si deux ensembles de zones peuvent decrire le meme dommage."""
    if not a or not b:
        return True  # information insuffisante : pas de contradiction affirmee
    expand = lambda z: z | ({"left", "right"} if "side" in z else set())  # noqa: E731
    ea, eb = expand(a), expand(b)
    if "side" in a and (eb & {"left", "right"}):
        return True
    if "side" in b and (ea & {"left", "right"}):
        return True
    return bool(ea & eb)


# --------------------------------------------------------------------------- mots-cles
# Recherche en MOT ENTIER (avec terminaisons usuelles -s/-e/-es/-d/-ed/-ing), jamais en
# sous-chaine : "panne" ne doit pas matcher "panneau", ni "dent" "accident", ni
# "feu" "feux". Une racine doit etre declaree explicitement avec "*" (percut* -> percutee).
_COMPOUNDS = {"pare-chocs": "parechocs", "pare chocs": "parechocs", "pare-choc": "parechocs",
              "pare-brise": "parebrise", "pare brise": "parebrise"}
_SUFFIX = r"(?:s|es|e|d|ed|ing)?"
_KW_CACHE: dict[str, re.Pattern] = {}


def _kw_text(text: str) -> str:
    t = normalize(text)
    for a, b in _COMPOUNDS.items():
        t = t.replace(a, b)
    return t


def _kw_pattern(k: str) -> re.Pattern:
    if k not in _KW_CACHE:
        stem = k.endswith("*")
        base = re.escape(_kw_text(k.rstrip("*")))
        tail = r"[a-z]*" if stem else _SUFFIX
        _KW_CACHE[k] = re.compile(rf"(?<![a-z0-9]){base}{tail}(?![a-z0-9])")
    return _KW_CACHE[k]


def find_keywords(text: str, keywords: list[str]) -> list[str]:
    """Mots-cles presents dans le texte (mot entier ou racine declaree)."""
    t = _kw_text(text)
    return [k for k in keywords if _kw_pattern(k).search(t)]


def has_keyword(text: str, keywords: list[str]) -> bool:
    return bool(find_keywords(text, keywords))


# --------------------------------------------------------------------------- type d'incident

INCIDENT_KEYWORDS = {
    "collision": ["collision", "collid*", "choc", "impact", "accroch*", "heurt*", "crash*", "manoeuvr*",
                  "accident", "percut*", "embout*", "tamponn*", "carambol*", "sortie de route", "rentre dans",
                  "sideswip*", "rear-end*", "rear end*", "shunt", "struck", "hit", "bump", "clipped", "scrape",
                  "ran into", "backed into", "reversed into", "fender"],
    "mechanical_failure": ["panne", "breakdown", "broke down", "failure", "engine fail*", "mechanical",
                           "boite de vitesse", "gearbox", "embrayage", "clutch", "turbo", "fuite d'huile",
                           "oil leak", "ne demarre", "will not start", "won't start", "probleme electrique",
                           "panne electrique", "electrical fault", "electrical failure", "batterie", "battery",
                           "alternat*", "moteur a lache", "casse moteur"],
    "theft": ["vol", "vole", "theft", "stolen"],
    "glass": ["bris de glace", "pare-brise", "windshield", "windscreen"],
    "fire": ["incendie", "fire", "en feu", "brule", "burnt"],
}


def infer_incident_type(text: str) -> str | None:
    # la panne prime : "engine failure without a collision" mentionne "collision"
    for itype in ("mechanical_failure", "theft", "glass", "fire", "collision"):
        if has_keyword(text, INCIDENT_KEYWORDS[itype]):
            return itype
    return None


SEVERITY_WORDS = {
    "severe": ["major", "majeur", "important", "grave", "severe", "total*", "destroyed", "detruit", "crush*",
               "ecras*", "considerable*"],
    "minor": ["minor", "leger", "legere", "petit*", "rayure", "scratch", "low speed", "faible vitesse"],
}


def text_severity(text: str) -> str | None:
    for level in ("severe", "minor"):
        if has_keyword(text, SEVERITY_WORDS[level]):
            return level
    return None


COVERAGE_ALIASES = {
    "collision_damage": ["collision", "dommages collision", "tous risques", "collision_damage"],
    "third_party_liability": ["responsabilite civile", "third_party", "tiers"],
    "theft": ["vol", "theft"],
    "glass": ["bris de glace", "glass"],
}


def normalize_coverage(value: str) -> str:
    t = normalize(value)
    for canon, aliases in COVERAGE_ALIASES.items():
        if any(a in t for a in aliases):
            return canon
    return slug(value).replace("-", "_")
