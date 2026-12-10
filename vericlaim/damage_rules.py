"""Physical plausibility filter + severity thresholds for car damage detections.

Ported from AutoScan AI (Tarpit59/car-damage-and-parts-segmentation, base/com/service/
damage_validation.py and config.py SEVERITY_RULES), adapted to VeriClaim's part names
(YOLO11n carparts-seg) and damage vocabulary.

Rules (a detection that breaks one is NOT shown as damage, it is kept as 'rejected' for audit):
  * any damage    : rejected if > 60 % of its mask lies outside every segmented car part
  * dent          : not on glass, lamps or wheels
  * scratch       : not on glass
  * shattered_glass : only on glass
  * broken_lamp   : only on head/tail lights
  * flat_tire     : only on a wheel
When the parts model found no part at all, nothing is filtered (no basis to judge).

Severity = % of the attributed part covered by the damage mask, per damage type
(minor / moderate / major / critical in AutoScan -> minor / moderate / severe here).
"""
from __future__ import annotations

from typing import Any

import numpy as np

GLASS = {"front_glass", "back_glass", "front_door_glass", "back_door_glass"}
LAMPS = {"front_light", "front_left_light", "front_right_light", "back_light", "back_left_light", "back_right_light"}
TYRES = {"wheel"}
OVERLAP_THRESHOLD = 0.20
UNKNOWN_DOMINANCE = 0.60

# % of part area -> level (AutoScan config.SEVERITY_RULES)
SEVERITY_RULES = {
    "scratch": [(1.5, "minor"), (4.0, "moderate"), (8.0, "major"), (999, "critical")],
    "dent": [(2.0, "minor"), (5.0, "moderate"), (10.0, "major"), (999, "critical")],
    "crack": [(1.0, "minor"), (3.0, "moderate"), (6.0, "major"), (999, "critical")],
    "shattered_glass": [(5.0, "major"), (999, "critical")],
    "broken_lamp": [(5.0, "major"), (999, "critical")],
    "flat_tire": [(999, "critical")],
}
TO_VERICLAIM = {"minor": "minor", "moderate": "moderate", "major": "severe", "critical": "severe"}
PENALTY = {"minor": 3, "moderate": 6, "major": 10, "critical": 15}


def overlapping_parts(mask: np.ndarray, parts: list[tuple[str, float, np.ndarray]]) -> tuple[set[str], float]:
    area = int(mask.sum())
    if area == 0:
        return set(), 0.0
    known = np.zeros_like(mask)
    op = set()
    for name, _, pm in parts:
        inter = mask & pm
        known |= inter
        if inter.sum() / area >= OVERLAP_THRESHOLD:
            op.add(name)
    return op, float(known.sum()) / area


def plausible(cls: str, mask: np.ndarray, parts: list[tuple[str, float, np.ndarray]]) -> tuple[bool, str]:
    """(is_plausible, reason)."""
    if not parts:
        return True, "aucune piece segmentee : pas de filtrage"
    op, known = overlapping_parts(mask, parts)
    if known < 1 - UNKNOWN_DOMINANCE:
        return False, f"{round(100 * (1 - known))} % du dommage hors carrosserie segmentee"
    if cls == "dent" and not (op - GLASS - LAMPS - TYRES):
        return False, "bosse impossible sur vitre / feu / roue"
    if cls == "scratch" and op & GLASS:
        return False, "rayure sur vitre (non retenue)"
    if cls == "shattered_glass" and not op & GLASS:
        return False, "bris de glace hors vitrage"
    if cls == "broken_lamp" and not (op & LAMPS and not op - LAMPS):
        return False, "feu casse hors optique"
    if cls == "flat_tire" and not op & TYRES:
        return False, "pneu creve hors roue"
    return True, "ok"


def severity(cls: str, coverage: float) -> tuple[str, str] | None:
    """(vericlaim_level, autoscan_level) from part coverage (0..1); None if no rule for this class."""
    rules = SEVERITY_RULES.get(cls)
    if not rules:
        return None
    pct = 100 * coverage
    for lim, lvl in rules:
        if pct <= lim:
            return TO_VERICLAIM[lvl], lvl
    return "severe", "critical"


def health_score(dets: list[dict[str, Any]]) -> int:
    """AutoScan 0-100 vehicle health score (100 - penalties)."""
    return max(0, 100 - sum(PENALTY.get(d.get("severity_detail") or "", 0) for d in dets))
