"""CLI entry point for running VeriClaim on a claim JSON or synthetic case."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from backend.config import is_offline_mode, load_optional_env
from backend.orchestrator import process_claim
from backend.schemas import DecisionResult, build_invalid_input_result

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SYNTHETIC_CLAIMS_PATH = _REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


def _invalid_json_result(reason: str) -> DecisionResult:
    return build_invalid_input_result(
        "UNKNOWN",
        reason,
        latency_ms=0.0,
        counterfactual=(
            "Could be adjudicated once a valid UTF-8 JSON object containing required "
            "claim fields is provided."
        ),
        subject_suffix="Invalid Submission Payload",
    )


def _load_claim(
    claim_path: str | None,
    synthetic_id: str | None,
) -> tuple[dict[str, Any] | None, Path | None, DecisionResult | None]:
    if synthetic_id:
        try:
            claims = json.loads(_SYNTHETIC_CLAIMS_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Failed to load synthetic dataset: {exc}") from exc
        for entry in claims:
            if entry.get("claim_id") == synthetic_id:
                return entry, _SYNTHETIC_CLAIMS_PATH.parent, None
        raise SystemExit(f"Synthetic claim not found: {synthetic_id}")

    if not claim_path:
        raise SystemExit("Provide a claim JSON path or --synthetic <CLAIM_ID>.")

    path = Path(claim_path).resolve()
    if not path.is_file():
        return None, None, _invalid_json_result(f"Claim file not found: {path}")

    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return (
            None,
            None,
            _invalid_json_result(f"Malformed claim JSON in {path.name}: {exc}"),
        )

    if not isinstance(parsed, dict):
        return (
            None,
            None,
            _invalid_json_result(f"Claim JSON in {path.name} must be a JSON object."),
        )

    return parsed, path.parent, None


async def _run_claim(
    claim: dict[str, Any],
    base_dir: Path | None,
    *,
    offline: bool,
) -> DecisionResult:
    _, result = await process_claim(claim, base_dir=base_dir, offline=offline)
    return result


def main(argv: list[str] | None = None) -> int:
    load_optional_env()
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
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Skip Ollama calls and use BM25 + deterministic template fallback.",
    )
    args = parser.parse_args(argv)

    offline = bool(args.offline or is_offline_mode())
    claim, base_dir, early_result = _load_claim(args.claim_path, args.synthetic)

    if early_result is not None:
        result = early_result
    else:
        assert claim is not None
        result = asyncio.run(_run_claim(claim, base_dir, offline=offline))

    payload = json.dumps(result.to_submission_dict(), indent=2, ensure_ascii=False)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")

    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
