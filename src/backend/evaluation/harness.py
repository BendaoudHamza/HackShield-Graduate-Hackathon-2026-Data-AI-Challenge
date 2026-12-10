"""Run labelled cases and measure.

Owner: Achraf. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def run_eval(cases_dir: Path) -> dict[str, Any]:
    """Write results/metrics.json and return it."""
    raise NotImplementedError
