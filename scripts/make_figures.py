"""Generate the committed evaluation figures.

Usage: ``python scripts/make_figures.py``.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from vericlaim.config import Settings
from vericlaim.evaluation.figures import generate_figures
from vericlaim.evaluation.harness import run_synthetic_suite
from vericlaim.ingest.policy import PolicyBook
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry

DATA_DIR = Path("data/synthetic-dataset")


def main() -> int:
    registry = load_clause_registry(
        DATA_DIR / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(DATA_DIR / "policies.json")
    pipeline = Pipeline(
        registry,
        book,
        Settings(var_dir=Path(tempfile.mkdtemp(prefix="vericlaim-figures-"))),
    )
    outcomes = run_synthetic_suite(pipeline, DATA_DIR)
    for path in generate_figures(outcomes, Path("results/figures")):
        print(f"figure written to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
