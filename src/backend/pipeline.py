"""The coordinator: plain code that runs every step in order.

Owner: Aymane. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from pathlib import Path

from models import Result


def run_claim(source: Path, claim_id: str) -> Result:
    """Run one claim. A failing step becomes an error record, never a crash.

    NotImplementedError must pass through, so unfinished stubs stay visible.
    """
    raise NotImplementedError
