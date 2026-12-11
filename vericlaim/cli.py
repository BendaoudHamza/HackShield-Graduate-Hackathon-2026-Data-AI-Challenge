"""S9 - Command line: ``python -m vericlaim run|demo``.

    python -m vericlaim run <claims.json> [--claim-id ID] [--out results/]
        Run one claim (or every claim of the file when it holds several and no id is given).
        Writes ``<id>.json`` (the decision, BUILD_GUIDE 1.6 fields plus ``reasoning`` and
        ``error_states``) and ``<id>.letter.txt`` (the draft letter) into ``--out``.

    python -m vericlaim demo [--data-dir data] [--out results/]
        Runs ``sample-claim/claim.json`` and CLM-SYN-001..004, prints one row per claim, writes the
        same two files for each, and writes ``example-decision.json`` from CLM-SYN-001. When
        ``synthetic-dataset/expected-results.json`` exists the synthetic rows are checked against it
        and the exit code is 1 if one of them does not match.

The pipeline never raises, so ``run`` always writes a decision; even an unreadable claims file gives a
human-review result named after the claim id (``UNKNOWN`` when there is none). Output file names are
derived from the claim id with a strict whitelist, so a hostile id cannot write outside ``--out``.
Output is plain ASCII.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vericlaim import intake
from vericlaim.orchestrator import CONTRACT_FILE_NAME, Pipeline, RunResult
from vericlaim.schemas import IntakeError

__all__ = ["decision_payload", "main", "result_summary", "safe_file_stem", "write_outputs"]

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = REPO_ROOT / "data"
DEFAULT_OUT_DIR = Path("results")
SYNTHETIC_IDS = ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004")
EXAMPLE_CLAIM_ID = "CLM-SYN-001"

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


# --------------------------------------------------------------------------- #
# Output files
# --------------------------------------------------------------------------- #


def safe_file_stem(claim_id: str) -> str:
    """A claim id reduced to ``[A-Za-z0-9._-]`` (no separators, no leading dot, at most 80 chars)."""
    stem = _UNSAFE.sub("_", str(claim_id)).strip("._")[:80]
    return stem or "UNKNOWN"


def decision_payload(result: RunResult) -> dict[str, Any]:
    """The decision as a JSON-ready dict: the BUILD_GUIDE 1.6 fields plus ``reasoning`` and ``error_states``."""
    return result.decision.model_dump(mode="json")


def result_summary(result: RunResult) -> dict[str, Any]:
    """Everything an API caller or a report needs about one run (JSON-ready)."""
    store = result.store
    return {
        "claim_id": result.claim_id,
        "decision": decision_payload(result),
        "risk_level": store.fraud.risk_level,
        "letter": result.letter,
        "errors": [{"state": e.state.value, "where": e.where, "message": e.message} for e in store.errors],
        "arbiter_source": result.arbiter_source,
        "warnings": list(result.warnings),
        "timings": dict(result.timings),
    }


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_outputs(result: RunResult, out_dir: Path) -> tuple[Path, Path]:
    """Write ``<id>.json`` and ``<id>.letter.txt`` into ``out_dir`` (created if needed)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_file_stem(result.claim_id)
    json_path = out_dir / f"{stem}.json"
    letter_path = out_dir / f"{stem}.letter.txt"
    _write_json(json_path, decision_payload(result))
    letter_path.write_text(result.letter, encoding="utf-8")
    return json_path, letter_path


# --------------------------------------------------------------------------- #
# Summary table
# --------------------------------------------------------------------------- #

COLUMNS = ("claim_id", "decision", "route", "risk (score)", "signals", "citations", "errors", "ms", "check")


def _row(result: RunResult, check: str = "-") -> tuple[str, ...]:
    d, store = result.decision, result.store
    clause_ids = [c for c in d.citations if c.startswith("C-")]
    evidence_count = sum(1 for c in d.citations if not c.startswith("C-"))
    citations = ",".join(clause_ids) + (f" +{evidence_count}ev" if evidence_count else "")
    states = sorted({e.state.value for e in store.errors})
    return (
        result.claim_id,
        d.decision,
        d.route,
        f"{store.fraud.risk_level} ({d.fraud_score:.2f})",
        ",".join(d.fraud_signals) or "-",
        citations or "-",
        ",".join(states) or "-",
        str(round(result.timings.get("total", 0.0) * 1000)),
        check,
    )


def format_table(rows: Sequence[Sequence[str]]) -> str:
    widths = [max(len(COLUMNS[i]), *(len(r[i]) for r in rows)) for i in range(len(COLUMNS))] if rows else [
        len(c) for c in COLUMNS
    ]

    def line(cells: Sequence[str]) -> str:
        return "  ".join(cell.ljust(width) for cell, width in zip(cells, widths)).rstrip()

    return "\n".join([line(COLUMNS), line(["-" * w for w in widths]), *(line(r) for r in rows)])


# --------------------------------------------------------------------------- #
# Expected results (demo check)
# --------------------------------------------------------------------------- #


def _load_expected(path: Path) -> dict[str, dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return {e["claim_id"]: e for e in data if isinstance(e, dict) and isinstance(e.get("claim_id"), str)} if isinstance(data, list) else {}


def _mismatches(result: RunResult, expected: dict) -> list[str]:
    d = result.decision
    problems: list[str] = []
    if d.decision != expected.get("coverage_decision"):
        problems.append(f"decision {d.decision} != {expected.get('coverage_decision')}")
    if d.route != expected.get("route"):
        problems.append(f"route {d.route} != {expected.get('route')}")
    if result.store.fraud.risk_level != expected.get("fraud_risk"):
        problems.append(f"risk {result.store.fraud.risk_level} != {expected.get('fraud_risk')}")
    missing = sorted(set(expected.get("required_citations", [])) - set(d.citations))
    if missing:
        problems.append(f"missing citations {missing}")
    return problems


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


def _claim_ids_in(path: Path) -> list[str] | None:
    """Ids of the claims in ``path`` (None when the file cannot be read: the pipeline reports it)."""
    try:
        return [str(raw.get("claim_id")) for raw in intake.load_raw_claims(path) if isinstance(raw.get("claim_id"), str)]
    except IntakeError:
        return None


def _pipeline(contract: str | None, policies: str | None) -> Pipeline:
    return Pipeline(contract_path=contract, policies_path=policies)


def cmd_run(args: argparse.Namespace) -> int:
    claims = Path(args.claims)
    pipeline = _pipeline(args.contract, args.policies)

    ids: list[str | None] = [args.claim_id]
    if args.claim_id is None:
        found = _claim_ids_in(claims)
        if found and len(found) > 1:
            ids = list(found)  # several claims and no id: run them all

    rows = []
    for claim_id in ids:
        result = pipeline.run(claims, claim_id)
        json_path, letter_path = write_outputs(result, Path(args.out))
        rows.append(_row(result))
        print(f"wrote {json_path} and {letter_path}")
    print()
    print(format_table(rows))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    data = Path(args.data_dir)
    sample = data / "sample-claim" / "claim.json"
    synthetic = data / "synthetic-dataset" / "claims.json"
    if not synthetic.is_file():
        print(f"error: {synthetic} not found (use --data-dir)", file=sys.stderr)
        return 2

    contract = data / "synthetic-dataset" / "contracts" / CONTRACT_FILE_NAME
    pipeline = _pipeline(str(contract) if contract.is_file() else None, None)
    expected = _load_expected(data / "synthetic-dataset" / "expected-results.json")
    out_dir = Path(args.out)

    runs: list[tuple[RunResult, str]] = []
    if sample.is_file():
        runs.append((pipeline.run(sample), "-"))
    failures = 0
    for claim_id in SYNTHETIC_IDS:
        result = pipeline.run(synthetic, claim_id)
        problems = _mismatches(result, expected[claim_id]) if claim_id in expected else None
        if problems:
            failures += 1
            for problem in problems:
                print(f"MISMATCH {claim_id}: {problem}", file=sys.stderr)
        runs.append((result, "-" if problems is None else ("OK" if not problems else "FAIL")))

    written = 0
    for result, _ in runs:
        write_outputs(result, out_dir)
        written += 2
        if result.claim_id == EXAMPLE_CLAIM_ID:
            _write_json(out_dir / "example-decision.json", decision_payload(result))
            written += 1

    print(format_table([_row(result, check) for result, check in runs]))
    print(f"\n{written} files written to {out_dir}")
    return 1 if failures else 0


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vericlaim", description="Explainable claim triage (draft decisions for a human).")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one claim from a claims file")
    run.add_argument("claims", help="path to a claims JSON file (one object or a list)")
    run.add_argument("--claim-id", help="id of the claim to run (optional when the file holds one claim)")
    run.add_argument("--out", default=str(DEFAULT_OUT_DIR), help="output folder (default: results)")
    run.add_argument("--contract", help="contract markdown file (default: found next to the data)")
    run.add_argument("--policies", help="policies.json (default: next to the claims file)")
    run.set_defaults(func=cmd_run)

    demo = sub.add_parser("demo", help="run the sample claim and the four reference cases")
    demo.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="data folder (default: <repo>/data)")
    demo.add_argument("--out", default=str(DEFAULT_OUT_DIR), help="output folder (default: results)")
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())