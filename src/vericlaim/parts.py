"""Small bilingual part vocabulary shared by extraction and cross-modal checks."""
import re
import unicodedata

PARTS = {
    "door": ("door", "portiere", "porte"),
    "fender": ("fender", "aile", "quarter panel", "panneau"),
    "bumper": ("bumper", "pare-chocs", "pare chocs", "bouclier"),
    "hood": ("hood", "capot", "bonnet"),
    "windshield": ("windshield", "pare-brise", "windscreen", "vitre", "window", "glass", "glace"),
    "wheel": ("wheel", "roue", "jante", "pneu", "tire"),
    "trunk": ("trunk", "coffre", "hayon", "tailgate"),
    "light": ("headlight", "taillight", "lamp", "light", "phare", "feu", "optique"),
    "mirror": ("mirror", "retroviseur"),
    "grille": ("grille", "calandre"),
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
