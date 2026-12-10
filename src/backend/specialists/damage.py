"""Evidence from damage images (pixels, never the text inside an SVG).

Owner: Achraf. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from pathlib import Path

from models import Evidence


def extract_damage(path: Path) -> list[Evidence]:
    """One damage or clear record per image; an error record if unusable."""
    raise NotImplementedError
