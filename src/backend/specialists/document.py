"""Evidence from the repair estimate (.txt or .pdf).

Owner: Achraf. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from pathlib import Path

from models import Evidence


def extract_document(path: Path) -> list[Evidence]:
    """Amount, date and zone; an error record if unreadable."""
    raise NotImplementedError
