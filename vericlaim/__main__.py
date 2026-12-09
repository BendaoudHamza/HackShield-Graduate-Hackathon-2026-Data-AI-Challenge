"""Run a synthetic claim from the command line."""

import argparse
import json
from pathlib import Path

from .pipeline import analyze_claim


def main():
    parser = argparse.ArgumentParser(description="Analyze a synthetic VeriClaim case.")
    parser.add_argument("claim_id")
    parser.add_argument(
        "--dataset", type=Path,
        default=Path(__file__).resolve().parent.parent / "data" / "synthetic-dataset",
    )
    args = parser.parse_args()
    try:
        result = analyze_claim(args.dataset, args.claim_id)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f"VeriClaim: {exc}\n")
    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
