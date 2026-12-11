"""Canonical damage-zone vocabulary shared by image and consistency stages.

Zone identifiers are stable ASCII keys; display labels are French to match the
repository's synthetic documents. Synonyms cover the phrasings found in the shipped
data and in common claim descriptions, and are matched longest-first so that
``portiere avant gauche`` never degrades to a broader zone.
"""

from __future__ import annotations

import re

from vericlaim.agents.common import fold_text

ZONE_DISPLAY: dict[str, str] = {
    "front_bumper": "pare-chocs avant",
    "rear_bumper": "pare-chocs arriere",
    "hood": "capot",
    "roof": "toit",
    "trunk": "coffre",
    "windshield": "pare-brise",
    "front_left_door": "portiere avant gauche",
    "front_right_door": "portiere avant droite",
    "rear_left_door": "portiere arriere gauche",
    "rear_right_door": "portiere arriere droite",
    "front_left_fender": "aile avant gauche",
    "front_right_fender": "aile avant droite",
    "rear_left_quarter": "aile arriere gauche",
    "rear_right_quarter": "aile arriere droite",
    "side_mirror": "retroviseur",
    "wheel": "roue",
    "body": "carrosserie",
    "unknown": "zone non determinee",
}

_SYNONYMS: dict[str, str] = {
    "pare-chocs avant": "front_bumper",
    "pare chocs avant": "front_bumper",
    "bouclier avant": "front_bumper",
    "front bumper": "front_bumper",
    "pare-chocs arriere": "rear_bumper",
    "pare chocs arriere": "rear_bumper",
    "bouclier arriere": "rear_bumper",
    "rear bumper": "rear_bumper",
    "capot": "hood",
    "hood": "hood",
    "toit": "roof",
    "roof": "roof",
    "coffre": "trunk",
    "hayon": "trunk",
    "trunk": "trunk",
    "pare-brise": "windshield",
    "pare brise": "windshield",
    "windshield": "windshield",
    "portiere avant gauche": "front_left_door",
    "porte avant gauche": "front_left_door",
    "front left door": "front_left_door",
    "portiere avant droite": "front_right_door",
    "porte avant droite": "front_right_door",
    "portiere arriere gauche": "rear_left_door",
    "porte arriere gauche": "rear_left_door",
    "portiere arriere droite": "rear_right_door",
    "porte arriere droite": "rear_right_door",
    "aile avant gauche": "front_left_fender",
    "aile avant droite": "front_right_fender",
    "aile arriere gauche": "rear_left_quarter",
    "aile arriere droite": "rear_right_quarter",
    "fender": "front_left_fender",
    "retroviseur": "side_mirror",
    "mirror": "side_mirror",
    "roue": "wheel",
    "wheel": "wheel",
    "carrosserie": "body",
    "body": "body",
}

_ZONE_PHRASES = sorted(_SYNONYMS.items(), key=lambda item: len(item[0]), reverse=True)


def canonical_zone(text: str) -> str | None:
    """Return the canonical zone mentioned in ``text``, if any."""
    folded = fold_text(text)
    for phrase, zone in _ZONE_PHRASES:
        if phrase in folded:
            return zone
    return None


def zones_in_text(text: str) -> set[str]:
    """Every canonical zone mentioned in ``text``.

    Matching is longest-first and each phrase is consumed once, so overlapping
    vocabulary cannot double-count a single mention and multi-zone descriptions
    (``aile avant gauche et portiere avant gauche``) return both zones.
    """
    folded = fold_text(text)
    found: set[str] = set()
    for phrase, zone in _ZONE_PHRASES:
        pattern = re.compile(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])")
        if pattern.search(folded):
            found.add(zone)
            folded = pattern.sub(" ", folded)
    compact = folded.replace(" ", "")
    for phrase, zone in _ZONE_PHRASES:
        if zone in found:
            continue
        if phrase.replace(" ", "") in compact:
            found.add(zone)
    return found


def zone_display(zone: str) -> str:
    """French display label for a canonical zone."""
    return ZONE_DISPLAY.get(zone, zone.replace("_", " "))
