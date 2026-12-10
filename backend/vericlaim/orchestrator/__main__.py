"""Command line: run dataset claims through the pipeline and print or save the decisions.

Examples::

    python -m vericlaim.orchestrator                          # 4 synthetic cases + sample
    python -m vericlaim.orchestrator CLM-SYN-003 --json       # one case, full summary as JSON
    python -m vericlaim.orchestrator --no-llm --write-results # regenerate results/*.json
    python -m vericlaim.orchestrator --save                   # also store the runs in SQLite
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from vericlaim.config import REPO_ROOT, Settings
from vericlaim.orchestrator.pipeline import Pipeline
from vericlaim.orchestrator.summary import DecisionSummary, summarize
from vericlaim.schemas import ClaimResult
from vericlaim.storage import ClaimRepository

SAMPLE = "sample"
RESULTS_DIR = REPO_ROOT / "results"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m vericlaim.orchestrator", description="Run VeriClaim on dataset claims."
    )
    parser.add_argument(
        "cases", nargs="*", help=f"claim ids of claims.json, or '{SAMPLE}' (default: all)"
    )
    parser.add_argument("--no-llm", action="store_true", help="force the deterministic path")
    parser.add_argument("--no-dense", action="store_true", help="BM25 retrieval only")
    parser.add_argument("--json", action="store_true", help="print the summaries as JSON")
    parser.add_argument("--save", action="store_true", help="store the runs in the SQLite DB")
    parser.add_argument(
        "--write-results",
        action="store_true",
        help="write results/example-decision.json (CLM-SYN-001) and "
        "results/reference-decisions.json (all cases)",
    )
    return parser.parse_args(argv)


def _row(summary: DecisionSummary, result: ClaimResult) -> str:
    amount = f"{summary.eligible_amount_eur:g}" if summary.eligible_amount_eur is not None else "-"
    duration = result.trace.duration_ms or 0.0
    return (
        f"{summary.claim_id:<13} {summary.decision:<13} {summary.route:<13} "
        f"{summary.fraud_risk or '-':<8} {','.join(summary.clause_ids) or '-':<11} "
        f"{amount:>7}  {','.join(summary.error_states) or '-':<20} {duration:7.0f} ms"
    )


async def _main(args: argparse.Namespace) -> int:
    overrides: dict[str, object] = {}
    if args.no_llm:
        overrides["llm_enabled"] = False
    if args.no_dense:
        overrides["rag_use_dense"] = False
    settings = Settings(**overrides)  # type: ignore[arg-type]
    pipeline = Pipeline(settings)
    synthetic_dir = settings.data_dir / "synthetic-dataset"
    cases = args.cases or [
        r["claim_id"]
        for r in json.loads((synthetic_dir / "claims.json").read_text(encoding="utf-8"))
    ] + [SAMPLE]

    results: list[ClaimResult] = []
    for case in cases:
        try:
            result = await (
                pipeline.run_sample() if case == SAMPLE else pipeline.run_synthetic(case)
            )
        except KeyError:
            print(f"unknown case: {case}", file=sys.stderr)
            return 2
        results.append(result)
    summaries = [summarize(r) for r in results]

    if args.json:
        print(json.dumps([s.model_dump(mode="json") for s in summaries], indent=2))
    else:
        print(
            f"{'claim':<13} {'decision':<13} {'route':<13} {'risk':<8} {'clauses':<11} "
            f"{'amount':>7}  {'errors':<20} {'time':>10}"
        )
        for summary, result in zip(summaries, results, strict=True):
            print(_row(summary, result))

    if args.save:
        repository = ClaimRepository(settings.db_path)
        for result in results:
            repository.save(result)
        print(f"{len(results)} run(s) stored in {settings.db_path.name}", file=sys.stderr)

    if args.write_results:
        _write_results(summaries)
    return 0


def _write_results(summaries: list[DecisionSummary], folder: Path = RESULTS_DIR) -> None:
    """Write the example decision and the reference decisions (stable, no trace ids)."""
    folder.mkdir(parents=True, exist_ok=True)
    stable = [s.model_dump(mode="json", exclude={"trace_id"}) for s in summaries]
    example = next((s for s in stable if s["claim_id"] == "CLM-SYN-001"), stable[0])
    (folder / "example-decision.json").write_text(
        json.dumps(example, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (folder / "reference-decisions.json").write_text(
        json.dumps(stable, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"wrote {folder / 'example-decision.json'} and reference-decisions.json", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    return asyncio.run(_main(_parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
