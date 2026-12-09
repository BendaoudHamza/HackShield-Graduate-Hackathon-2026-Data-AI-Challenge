"""CLI entry point for running VeriClaim on a claim JSON or synthetic case."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

from backend.orchestrator import process_claim

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SYNTHETIC_CLAIMS_PATH = _REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


def _load_claim(
    claim_path: Optional[str],
    synthetic_id: Optional[str],
) -> tuple[dict[str, Any], Path]:
    if synthetic_id:
        try:
            claims = json.loads(_SYNTHETIC_CLAIMS_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Failed to load synthetic dataset: {exc}") from exc
        for entry in claims:
            if entry.get("claim_id") == synthetic_id:
                return entry, _SYNTHETIC_CLAIMS_PATH.parent
        raise SystemExit(f"Synthetic claim not found: {synthetic_id}")

    if not claim_path:
        raise SystemExit("Provide a claim JSON path or --synthetic <CLAIM_ID>.")

    path = Path(claim_path).resolve()
    if not path.is_file():
        raise SystemExit(f"Claim file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8")), path.parent
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Failed to parse claim JSON {path}: {exc}") from exc


def main(argv: Optional[list[str]] = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Run VeriClaim adjudication on an auto claim JSON file."
    )
    parser.add_argument(
        "claim_path",
        nargs="?",
        help="Path to a claim JSON file (e.g., data/sample-claim/claim.json).",
    )
    parser.add_argument(
        "--synthetic",
        help="Run a specific synthetic case by ID (e.g., CLM-SYN-001).",
    )
    parser.add_argument(
        "--output",
        help="Optional output path to write the serialized decision JSON.",
    )
    args = parser.parse_args(argv)

    claim, base_dir = _load_claim(args.claim_path, args.synthetic)
    _, result = asyncio.run(process_claim(claim, base_dir=base_dir))
    payload = json.dumps(result.to_submission_dict(), indent=2, ensure_ascii=False)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")

    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
