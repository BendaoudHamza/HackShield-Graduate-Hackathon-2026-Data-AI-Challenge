"""Temporary shortcut for the synthetic SVG drawings of the dataset: read their <title> and <desc> text instead of
running a model. Removed once the dataset has real photos.

    <desc>Vehicule vu de cote avec une zone rouge sur la portiere avant gauche.</desc>
    -> damaged, zone "portiere avant gauche"
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The file is read as plain text with bounded patterns: no XML parser, so no entity expansion on uploaded SVGs.
_MAX_BYTES = 200_000
_TEXT_TAG = re.compile(r"<(title|desc)\b[^>]*>([^<]{1,500})</\1\s*>", re.IGNORECASE)
_ZONE = re.compile(r"\bsur (?:la |le |les |l')([^.,;]{3,80})", re.IGNORECASE)
_NO_DAMAGE = ("sans dommage", "intact", "no damage", "undamaged")


@dataclass(frozen=True)
class SvgReading:
    """What a drawing's text says: is the car damaged, the sentence describing it, and the zone if named."""

    damaged: bool
    text: str
    zone: str | None


def read_svg(content: bytes) -> SvgReading | None:
    """Read a drawing's <title> and <desc>. Returns None when it has neither."""
    text = content[:_MAX_BYTES].decode(errors="ignore")
    found = {tag.lower(): value.strip() for tag, value in _TEXT_TAG.findall(text)}
    if not found:
        return None
    sentence = found.get("desc") or found["title"]
    all_text = " ".join(found.values()).casefold()
    damaged = not any(words in all_text for words in _NO_DAMAGE)
    zone = _ZONE.search(sentence) if damaged else None
    return SvgReading(damaged=damaged, text=sentence, zone=zone.group(1).strip() if zone else None)
