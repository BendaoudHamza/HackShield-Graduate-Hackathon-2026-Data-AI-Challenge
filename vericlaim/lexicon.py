"""Small bilingual (EN/FR) term lists used to tag descriptions and image metadata."""

import re
import unicodedata

SEVERITY_TERMS: dict[str, tuple[str, ...]] = {
    "major": (
        "major",
        "severe",
        "important",
        "total",
        "heavy",
        "extensive",
        "total loss",
        "majeur",
        "majeurs",
        "grave",
        "graves",
        "importants",
        "importante",
        "importantes",
    ),
    "minor": ("minor", "low speed", "slight", "superficial", "mineur", "leger", "legere", "superficiel"),
}

ZONE_TERMS: dict[str, tuple[str, ...]] = {
    "front": ("front", "avant"),
    "rear": ("rear", "back", "arriere"),
    "left": ("left", "gauche"),
    "right": ("right", "droite", "droit"),
    "side": ("side", "lateral", "laterale"),
    "door": ("door", "portiere", "porte"),
    "bumper": ("bumper", "pare chocs", "pare choc", "parechoc"),
    "wing": ("wing", "fender", "aile"),
    "engine": ("engine", "moteur"),
    "glass": ("windshield", "window", "glass", "pare brise", "vitre"),
}

MECHANICAL_ZONE_TAGS = frozenset({"engine"})

NO_DAMAGE_PATTERN = re.compile(
    r"\b(aucun dommage|pas de dommage|sans dommage|no (?:visible |notable )?damage|intacte?)\b"
)


def normalize_text(text: str) -> str:
    """Lowercase, strip accents and turn hyphens/underscores into spaces."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[-_]+", " ", ascii_text.lower())


def damage_category(zone_tags: list[str]) -> str:
    """Classify a repair zone: 'mechanical' (engine), 'body' (panels, glass, lights) or 'unknown'."""
    if MECHANICAL_ZONE_TAGS.intersection(zone_tags):
        return "mechanical"
    return "body" if zone_tags else "unknown"


def find_terms(text: str, lexicon: dict[str, tuple[str, ...]]) -> tuple[list[str], list[str]]:
    """Return (matched tags, matched surface terms) for a lexicon, in lexicon order."""
    norm = normalize_text(text)
    tags: list[str] = []
    words: list[str] = []
    for tag, terms in lexicon.items():
        hits = [t for t in terms if re.search(rf"\b{re.escape(t)}\b", norm)]
        if hits:
            tags.append(tag)
            words.extend(hits)
    return tags, words
