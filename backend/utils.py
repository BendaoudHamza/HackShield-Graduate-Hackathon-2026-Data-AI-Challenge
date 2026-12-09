"""Shared deterministic validation and normalization helpers."""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any, Optional

_ISO_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_finite_number(value: Any) -> bool:
    """Return True if value is a finite int/float (excluding bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def parse_iso_date(value: Any) -> Optional[date]:
    """Parse strict ISO date (YYYY-MM-DD) or ISO datetime string into date."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if _ISO_DATE_ONLY_RE.match(raw):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def canonical_damage_zones(raw_zone: Optional[str]) -> set[str]:
    """Map bilingual damage zone text into canonical vehicle side/end labels."""
    if not raw_zone:
        return set()
    lower = raw_zone.lower()
    zones: set[str] = set()

    has_left = any(kw in lower for kw in ("left", "gauche"))
    has_right = any(kw in lower for kw in ("right", "droit", "droite"))
    has_side_part = any(
        kw in lower
        for kw in ("lateral", "latéral", "portiere", "portière", "door", "aile", "fender")
    )

    if has_left:
        zones.add("left_side")
    if has_right:
        zones.add("right_side")
    if has_side_part and not (has_left or has_right):
        zones.update(("left_side", "right_side"))

    if any(kw in lower for kw in ("bumper", "pare-chocs", "capot", "hood")) or (
        not has_side_part and any(kw in lower for kw in ("front", "avant"))
    ):
        zones.add("front")

    if any(kw in lower for kw in ("coffre", "trunk")) or (
        not has_side_part and any(kw in lower for kw in ("rear", "arriere", "arrière"))
    ):
        zones.add("rear")

    return zones
