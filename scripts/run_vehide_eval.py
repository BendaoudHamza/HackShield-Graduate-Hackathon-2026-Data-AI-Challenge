"""Run the VehiDE subset evaluation and print the metrics as JSON.

Usage: ``python scripts/run_vehide_eval.py [--limit 30]``.

Requires the downloaded dataset under ``data/vehide`` and the optional vision extra.
Without either, the evaluation reports its skip reason instead of failing.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vericlaim.config import load_settings
from vericlaim.evaluation.vehide import evaluate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default="data/vehide")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--split", choices=["train", "val"], default="val")
    parser.add_argument("--out", help="write the metrics JSON to this file")
    args = parser.parse_args()

    result = evaluate(
        Path(args.data_dir),
        load_settings(),
        limit_per_class=args.limit,
        split=args.split,
    )
    payload = json.dumps(result.model_dump(), indent=2)
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(payload + "\n", encoding="utf-8")
        print(f"metrics written to {output}")
    else:
        print(payload)
    return 0 if result.skipped_reason is None else 2


if __name__ == "__main__":
    raise SystemExit(main())
