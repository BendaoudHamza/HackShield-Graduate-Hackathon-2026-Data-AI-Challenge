"""Command line: evaluate contract analysis (Task 05) on labelled claims.

    python -m vericlaim.contract [claims.json] [--allowed-root DIR] [--expected FILE] [--top-k 3] [--bm25-only] [--json OUT]

Runs the pipeline on each claim (no output written to runs/), applies the
coverage rules and clause retrieval, and compares the selected clauses with the
labels' required citations. Exit code 0 when no in-scope required clause is
missed, 1 otherwise, 2 on a setup error. Works offline (BM25 only when the
embedding model is not available).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path

from vericlaim.config import DATA_DIR, get_settings
from vericlaim.contract.analysis import DEFAULT_TOP_K, ContractAnalyzer
from vericlaim.contract.clauses import ContractFileError
from vericlaim.contract.evaluate import DEFERRED_CLAUSES, evaluate, load_expected
from vericlaim.intake import PolicyFileError
from vericlaim.intake.loader import display_path
from vericlaim.pipeline.orchestrator import Orchestrator

DEFAULT_CLAIMS = DATA_DIR / "synthetic-dataset" / "claims.json"
DEFAULT_EXPECTED = DATA_DIR / "synthetic-dataset" / "expected-results.json"


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vericlaim.contract",
                                     description="Evaluate coverage rules and clause retrieval (VeriClaim Task 05).")
    parser.add_argument("claims", type=Path, nargs="?", default=DEFAULT_CLAIMS, help="claim JSON file")
    parser.add_argument("--expected", type=Path, default=DEFAULT_EXPECTED, help="labels with required_citations")
    parser.add_argument("--allowed-root", type=Path, default=None, help="attachment root directory (default: data/)")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="retrieval depth (default 3)")
    parser.add_argument("--bm25-only", action="store_true", help="disable dense retrieval")
    parser.add_argument("--json", type=Path, default=None, help="also write the report as JSON to this file")
    parser.add_argument("-v", "--verbose", action="store_true", help="log pipeline steps")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    if args.bm25_only:
        settings = replace(settings, embedding_model=None)
    try:
        analyzer = ContractAnalyzer.default(settings, top_k=args.top_k)
        expected = load_expected(args.expected)
        results = Orchestrator(settings=settings, allowed_root=args.allowed_root or DATA_DIR).process_file(args.claims)
    except (ContractFileError, PolicyFileError, OSError, ValueError) as exc:
        print(f"setup error: {exc}", file=sys.stderr)
        return 2

    report = evaluate(results, analyzer, expected)
    print(f"retrieval: {report.retrieval_mode}, top-{report.top_k}"
          + (f" ({analyzer.retriever.dense_error})" if analyzer.retriever.dense_error else ""))
    print(f"{'claim':<14} {'clauses (rules)':<20} {'required':<14} {'missed':<8} {'deferred':<9} retrieval ranks")
    for c in report.claims:
        ranks = ", ".join(f"{cid}:{r if r is not None else '-'}" for cid, r in c.ranks.items()) or "-"
        print(f"{c.claim_id:<14} {', '.join(c.applicable) or '-':<20} {', '.join(c.required) or '-':<14} "
              f"{', '.join(c.missed) or '-':<8} {', '.join(c.deferred) or '-':<9} {ranks}")
    probes = ", ".join(f"{cid}->{hits[0] if hits else '-'}" for cid, hits in report.probes.items())
    print(f"citation recall (in scope): {_pct(report.citation_recall)} | retrieval recall@{report.top_k}: "
          f"{_pct(report.retrieval_recall)} | MRR: {report.mrr:.2f} | probe accuracy@1: "
          f"{_pct(report.probe_accuracy)} ({probes})" if report.mrr is not None else "no clause selected")
    for cid, why in DEFERRED_CLAUSES.items():
        print(f"deferred: {cid} {why}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report.to_json_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"report written to {display_path(args.json)}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
