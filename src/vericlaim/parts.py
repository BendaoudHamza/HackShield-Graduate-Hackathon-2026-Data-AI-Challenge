"""Small bilingual part vocabulary shared by extraction and cross-modal checks."""
import re
import unicodedata

PARTS = {
    "door": ("door", "portiere", "porte"),
    "fender": ("fender", "aile"),
    "bumper": ("bumper", "pare-chocs", "pare chocs"),
    "hood": ("hood", "capot"),
    "windshield": ("windshield", "pare-brise"),
    "wheel": ("wheel", "roue"),
    "trunk": ("trunk", "coffre"),
}
POSITIONS = {"front": ("front", "avant"), "rear": ("rear", "arriere"),
             "left": ("left", "gauche"), "right": ("right", "droite")}


def tokens(text: str, vocabulary=PARTS) -> set[str]:
    normalized = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return {key for key, terms in vocabulary.items()
            if any(re.search(r"\b" + term + r"s?\b", normalized) for term in terms)}


def zone_label(text: str) -> str:
    """Keep only controlled part and position names when reading document fields."""
    return " ".join(sorted(tokens(text) | tokens(text, POSITIONS))) or "unknown"
