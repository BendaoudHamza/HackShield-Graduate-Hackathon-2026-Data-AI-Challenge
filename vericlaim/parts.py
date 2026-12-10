"""Vehicle-part lexicon shared by the constat, the devis and the photo models.

Every textual mention ("pare choc avant", "Aile AVG", "Parabole cote droite", "Capot Moteur")
is mapped to a canonical part with a longitudinal zone (front / rear / middle / roof / internal)
and a side (left / right / None). Comparisons between documents are done on these canonical
parts, never on raw strings.

Moroccan garage vocabulary is included ("parabole" = pare-brise, "masque avant" = face avant).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass

# canonical -> (default zone, label_fr, kind) ; kind: body | glass | light | mechanical | trim | wheel | structure
PARTS: dict[str, tuple[str, str, str]] = {
    "front_bumper": ("front", "pare-chocs avant", "body"),
    "rear_bumper": ("rear", "pare-chocs arriere", "body"),
    "hood": ("front", "capot", "body"),
    "trunk": ("rear", "coffre / hayon", "body"),
    "grille": ("front", "calandre", "trim"),
    "front_panel": ("front", "face avant / masque avant", "structure"),
    "front_fender": ("front", "aile avant", "body"),
    "rear_fender": ("rear", "aile arriere", "body"),
    "front_door": ("middle", "porte avant", "body"),
    "rear_door": ("middle", "porte arriere", "body"),
    "door": ("middle", "portiere", "body"),
    "mirror": ("middle", "retroviseur", "trim"),
    "headlight": ("front", "phare avant", "light"),
    "fog_light": ("front", "antibrouillard", "light"),
    "indicator": ("front", "clignotant / repetiteur", "light"),
    "taillight": ("rear", "feu arriere", "light"),
    "windshield": ("front", "pare-brise", "glass"),
    "rear_window": ("rear", "lunette arriere", "glass"),
    "side_window": ("middle", "vitre laterale", "glass"),
    "roof": ("roof", "toit / pavillon", "body"),
    "sill": ("middle", "bas de caisse", "body"),
    "wheel": ("middle", "roue / jante / pneu", "wheel"),
    "radiator": ("internal_front", "radiateur", "mechanical"),
    "washer_tank": ("internal_front", "reservoir lave-glace", "mechanical"),
    "bumper_beam": ("internal_front", "traverse / absorbeur", "structure"),
    "engine": ("internal", "moteur", "mechanical"),
    "gearbox": ("internal", "boite de vitesses", "mechanical"),
    "suspension": ("internal", "train / suspension", "mechanical"),
    "trim_strip": ("unknown", "baguette / enjoliveur", "trim"),
    "license_plate": ("unknown", "plaque / support de plaque", "trim"),
}

OPERATIONS = {
    "labour": ("main d'oeuvre", "main-d'oeuvre", "main d oeuvre", "mo ", "labour", "labor", "heures"),
    "paint": ("peinture", "ingredient", "vernis", "paint"),
    "repair": ("dressage", "redressage", "debosselage", "reparation", "repar"),
    "replacement": ("remplacement", "fourniture", "neuf", "replacement"),
    "disassembly": ("depose", "demontage", "repose", "montage"),
}

# (regex on normalised text, canonical). Order matters: most specific first.
_PATTERNS: list[tuple[str, str]] = [
    (r"pare[\s-]?chocs?\s*(av|avant)\b|bouclier\s*av|front\s*bumper|bumper\s*front", "front_bumper"),
    (r"pare[\s-]?chocs?\s*(ar|arr|arriere)\b|bouclier\s*ar|rear\s*bumper|back\s*bumper|bumper\s*rear", "rear_bumper"),
    (r"baguette|moulure|enjoliveur(?!\s*de\s*roue)", "trim_strip"),
    (r"calandre|grille", "grille"),
    (r"pare[\s-]?brise|parabole|windshield", "windshield"),
    (r"lunette\s*(ar|arriere)?|vitre\s*arriere", "rear_window"),
    (r"vitre|glace\s*(de\s*)?porte", "side_window"),
    (r"capot|\bhood\b|bonnet", "hood"),
    (r"hayon|coffre|malle|trunk|tailgate", "trunk"),
    (r"masque|face\s*avant|facade", "front_panel"),
    (r"aile\s*(ar|arr|arriere)|rear\s*fender", "rear_fender"),
    (r"\baile\b|fender", "front_fender"),
    (r"(porte|portiere)\s*(ar|arr|arriere)", "rear_door"),
    (r"(porte|portiere)\s*(av|avant)", "front_door"),
    (r"porte|portiere|\bdoor\b", "door"),
    (r"retro(viseur)?", "mirror"),
    (r"anti[\s-]?brouillard", "fog_light"),
    (r"feu\s*(ar|arr|arriere)|feux\s*arriere|stop|taillight", "taillight"),
    (r"phare|optique|projecteur|headl(amp|ight)", "headlight"),
    (r"clignotant|repetiteur|signal", "indicator"),
    (r"bas\s*de\s*caisse|seuil", "sill"),
    (r"pavillon|toit", "roof"),
    (r"jante|pneu|roue|enjoliveur\s*de\s*roue", "wheel"),
    (r"radiateur", "radiator"),
    (r"reservoir.*(eau|lave)|lave[\s-]?glace", "washer_tank"),
    (r"traverse|absorbeur|renfort\s*pare", "bumper_beam"),
    (r"\bmoteur\b|\bengine\b|culasse|vilebrequin|piston", "engine"),
    (r"boite\s*(de\s*)?vitesse", "gearbox"),
    (r"suspension|amortisseur|triangle|cardan|direction", "suspension"),
    (r"plaque|support\s*plaque", "license_plate"),
]

# "Capot Moteur" is the hood, not the engine.
_HOOD_FIX = re.compile(r"capot\s*moteur")


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    t = t.replace("'", " ").replace("_", " ")
    return re.sub(r"\s+", " ", t).strip()


def side_of(text: str) -> str | None:
    t = f" {norm(text)} "
    left = re.search(r"\b(gauche|gche|avg|arg|left)\b|\b(av|ar|arr|cote)\s*g\b", t)
    right = re.search(r"\b(droite?|dte|avd|ard|right)\b|\b(av|ar|arr|cote)\s*d\b", t)
    if left and not right:
        return "left"
    if right and not left:
        return "right"
    return None


def zone_word(text: str) -> str | None:
    t = f" {norm(text)} "
    front = re.search(r"\b(avant|av|avg|avd|front|frontal|face)\b", t)
    rear = re.search(r"\b(arriere|ar|arr|arg|ard|rear|back)\b", t)
    if front and not rear:
        return "front"
    if rear and not front:
        return "rear"
    return None


@dataclass(frozen=True)
class PartRef:
    canonical: str
    label: str
    zone: str  # front | rear | middle | roof | internal_front | internal | unknown
    side: str | None
    kind: str
    source_text: str

    def to_dict(self) -> dict:
        return asdict(self)

    def describe(self) -> str:
        s = {"left": " gauche", "right": " droit(e)"}.get(self.side or "", "")
        return f"{self.label}{s}"


def parse_part(text: str) -> PartRef | None:
    t = _HOOD_FIX.sub("capot", norm(text))
    for pat, canon in _PATTERNS:
        if re.search(pat, t):
            zone, label, kind = PARTS[canon]
            zw = zone_word(t)
            if canon in ("door", "mirror", "side_window", "wheel", "sill", "trim_strip", "indicator") and zw:
                zone = zw if canon != "door" else "middle"
            if canon == "trim_strip" and zw:
                zone = zw
            return PartRef(canon, label, zone, side_of(t), kind, text.strip())
    return None


def operation_of(text: str) -> str | None:
    t = f" {norm(text)} "
    for op, words in OPERATIONS.items():
        if any(w in t for w in words):
            return op
    return None


def parse_parts_list(text: str) -> list[PartRef]:
    """Split a free-text damage description ("aile avant gauche et portiere avant gauche")."""
    out = []
    for chunk in re.split(r",|;|\bet\b|\+|/|\n|\band\b", norm(text)):
        p = parse_part(chunk)
        if p and p not in out:
            out.append(p)
    if not out:
        p = parse_part(text)
        if p:
            out.append(p)
    return out


# --- photo model part names (yolo11n-carparts-seg) -> canonical
YOLO_PARTS = {
    "front_bumper": ("front_bumper", None), "back_bumper": ("rear_bumper", None), "hood": ("hood", None),
    "trunk": ("trunk", None), "tailgate": ("trunk", None), "back_door": ("trunk", None),
    "front_glass": ("windshield", None), "back_glass": ("rear_window", None),
    "front_left_door": ("front_door", "left"), "front_right_door": ("front_door", "right"),
    "back_left_door": ("rear_door", "left"), "back_right_door": ("rear_door", "right"), "front_door": ("front_door", None),
    "front_left_light": ("headlight", "left"), "front_right_light": ("headlight", "right"), "front_light": ("headlight", None),
    "back_left_light": ("taillight", "left"), "back_right_light": ("taillight", "right"), "back_light": ("taillight", None),
    "left_mirror": ("mirror", "left"), "right_mirror": ("mirror", "right"), "wheel": ("wheel", None),
    # RF-DETR parts model (AutoScan AI) vocabulary, see rfdetr_models.PARTS_MAP
    "fender": ("front_fender", None), "grille": ("grille", None), "roof": ("roof", None),
    "running_board": ("sill", None), "side_mirror": ("mirror", None), "front_door_glass": ("side_window", None),
    "back_door_glass": ("side_window", None), "quarter_panel": ("rear_fender", None), "rear_door": ("rear_door", None),
}


def from_yolo(name: str) -> PartRef | None:
    if name not in YOLO_PARTS:
        return None
    canon, side = YOLO_PARTS[name]
    zone, label, kind = PARTS[canon]
    return PartRef(canon, label, zone, side, kind, name)


# ------------------------------------------------------------------ compatibility
SECONDARY_OK = {  # parts that commonly accompany a primary impact zone (need justification, not fraud)
    "front": {"radiator", "washer_tank", "bumper_beam", "grille", "front_panel", "fog_light", "license_plate", "trim_strip",
              "indicator", "headlight", "hood", "front_fender"},
    "rear": {"license_plate", "trim_strip", "taillight", "trunk", "rear_fender"},
}


def compatible(declared: PartRef, other: PartRef) -> str:
    """Return 'match' | 'adjacent' | 'side_conflict' | 'zone_conflict' | 'unrelated' | 'unknown'."""
    if other.kind == "mechanical" and other.zone == "internal":
        return "unrelated"
    dz, oz = _long(declared), _long(other)
    if dz and oz and dz != oz and {dz, oz} <= {"front", "rear"}:
        return "zone_conflict"
    if declared.side and other.side and declared.side != other.side:
        return "side_conflict"
    if declared.canonical == other.canonical:
        return "match"
    if dz and oz and dz == oz:
        return "adjacent"
    if dz in ("front", "rear") and other.canonical in SECONDARY_OK.get(dz, set()):
        return "adjacent"
    if "middle" in (dz, oz) and (declared.side == other.side or None in (declared.side, other.side)):
        end = declared if oz == "middle" else other  # the front/rear part next to a door / side panel
        if end.canonical in SIDE_NEIGHBOURS or _long(end) == "middle":
            return "adjacent"
        return "unknown"  # e.g. rear bumper vs left door: not neighbours
    return "unknown"


SIDE_NEIGHBOURS = {"front_fender", "rear_fender", "wheel", "sill", "mirror", "side_window"}


def _long(p: PartRef) -> str | None:
    if p.zone in ("front", "internal_front"):
        return "front"
    if p.zone == "rear":
        return "rear"
    if p.canonical in ("front_door",):
        return "middle"
    if p.zone == "middle":
        return "middle"
    return None
