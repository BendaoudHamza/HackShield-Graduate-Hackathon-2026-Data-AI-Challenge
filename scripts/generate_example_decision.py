"""Generate the required AXA example from the actual CLM-SYN-001 engine output."""

from __future__ import annotations

import json
from pathlib import Path

from backend.core.synthetic_pipeline import run_official_cases
from backend.evidence.validators import validate_against_official_schema


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "results" / "example-decision.json"


def main() -> int:
    store, decision = run_official_cases()["CLM-SYN-001"]
    validate_against_official_schema(store)
    if decision.decision.value != "covered" or decision.route.value != "automatic":
        raise RuntimeError("CLM-SYN-001 did not produce the expected covered/automatic result")
    if decision.eligible_amount_eur != 1550 or not {"C-01", "C-05"} <= set(decision.citations):
        raise RuntimeError("CLM-SYN-001 amount or contractual citations are not compliant")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(decision.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(OUTPUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
