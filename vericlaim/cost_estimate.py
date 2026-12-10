"""Photo-based repair cost estimate (Fiche: 'estimation de la gravite et du cout').

A SYNTHETIC price grid (EUR, hors taxe, mid-range car) per part family x action, where the action
follows the severity (minor -> paint/smart repair, moderate -> repair + paint, severe or
glass/lamp/missing part -> replace). Output is a RANGE, written to the EvidenceStore as an
information-only evidence (`ev-image-cost-estimate`): it never decides coverage and never
feeds the fraud score; it is compared to the devis only as an indication for the handler.
"""
from __future__ import annotations

from typing import Any

# family -> (paint/smart repair, repair+paint, replace) in EUR, synthetic
GRID = {
    "bumper": (180, 380, 650), "door": (220, 480, 1100), "hood": (250, 520, 950), "fender": (190, 420, 700),
    "trunk": (230, 480, 1000), "roof": (300, 700, 1600), "lamp": (0, 160, 420), "glass": (0, 90, 380),
    "windshield": (0, 120, 620), "mirror": (60, 120, 260), "wheel": (0, 90, 320), "grille": (60, 140, 300),
    "sill": (160, 360, 650), "other": (150, 350, 700),
}
LABOUR_MARGIN = (0.85, 1.25)  # range around the grid value (labour rates, brand)
HEAVY = {"broken_lamp", "shattered_glass", "missing_part", "hole", "phare_casse", "vitre_brisee", "piece_manquante",
         "trou", "flat_tire"}


def family(part: str | None) -> str:
    # Order matters: "door_glass" must be tested before "door" and "glass" so a broken door
    # window is priced as glass, not as a whole door.
    p = (part or "").lower()
    for key, fam in (("bumper", "bumper"), ("door_glass", "glass"), ("front_glass", "windshield"),
                     ("back_glass", "glass"), ("glass", "glass"), ("door", "door"), ("hood", "hood"),
                     ("fender", "fender"), ("quarter", "fender"), ("trunk", "trunk"), ("tailgate", "trunk"),
                     ("roof", "roof"), ("light", "lamp"), ("lamp", "lamp"), ("mirror", "mirror"),
                     ("wheel", "wheel"), ("tire", "wheel"), ("grille", "grille"), ("running_board", "sill")):
        if key in p:
            return fam
    return "other"


def action(damage_class: str, severity: str) -> int:
    # Index into the GRID tuple: 0 = paint / smart repair, 1 = repair + paint, 2 = replace.
    # A broken lamp or glass cannot be repaired, whatever its size.
    if damage_class in HEAVY or severity == "severe":
        return 2
    return 1 if severity == "moderate" else 0


ACTION_FR = ("peinture / debosselage sans peinture", "reparation + peinture", "remplacement")


def estimate(views: list[dict[str, Any]]) -> dict[str, Any] | None:
    """One line per (part, action), the heaviest action wins when several detections hit one part."""
    lines: dict[str, dict] = {}
    for v in views:
        for d in v.get("detections") or []:
            fam = family(d.get("part") or d.get("location"))
            act = action(d.get("damage_class", ""), d.get("severity", "minor"))
            price = GRID[fam][act] or GRID[fam][min(act + 1, 2)]
            key = d.get("part") or d.get("location") or fam
            if key not in lines or lines[key]["action_level"] < act:
                lines[key] = {"part": key, "family": fam, "action_level": act, "action": ACTION_FR[act],
                              "damage": d.get("damage_class"), "severity": d.get("severity"), "base_eur": price}
    if not lines:
        return None
    base = sum(x["base_eur"] for x in lines.values())
    return {"low_eur": round(base * LABOUR_MARGIN[0], -1), "high_eur": round(base * LABOUR_MARGIN[1], -1),
            "base_eur": base, "lines": list(lines.values()), "currency": "EUR",
            "method": "grille-synthetique-piece-x-gravite"}


def compare(est: dict[str, Any] | None, devis_eur: float | None) -> str | None:
    if not est or not devis_eur:
        return None
    lo, hi = est["low_eur"], est["high_eur"]
    if devis_eur > 2 * hi:
        return f"Devis ({devis_eur:g} EUR) plus de 2x au-dessus de l'estimation photo ({lo:g}-{hi:g} EUR) : a verifier."
    if devis_eur < 0.5 * lo:
        return f"Devis ({devis_eur:g} EUR) nettement sous l'estimation photo ({lo:g}-{hi:g} EUR)."
    return f"Devis ({devis_eur:g} EUR) coherent avec l'estimation photo ({lo:g}-{hi:g} EUR)."
