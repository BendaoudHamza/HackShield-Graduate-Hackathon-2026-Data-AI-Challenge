"""Command line: process a claim file and write ``runs/<claim_id>/`` outputs.

    python -m vericlaim.pipeline claims.json [--allowed-root DIR] [--contract] [--runs-dir DIR] [--no-save] [-v]

``--contract`` adds the Task 05 contract analysis (coverage rules + clause
retrieval) and its ``ev-contract-c-0x`` evidences to each store.

Exit code: 0 when every claim was processed (completed, partial or rejected as
invalid input) and saved; 1 when a claim failed, its store was invalid, or an
output could not be written; 2 on a setup error (e.g. unreadable policy registry).
Works offline; no API key is needed.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from vericlaim.config import DATA_DIR, get_settings
from vericlaim.contract import ContractAnalyzer, ContractFileError
from vericlaim.intake import DEFAULT_POLICIES_PATH, PolicyFileError, load_policies
from vericlaim.intake.loader import display_path
from vericlaim.models.processing import ProcessingStatus
from vericlaim.pipeline.orchestrator import Orchestrator
from vericlaim.pipeline.output import OutputError, save_results

PROBLEM_STATUSES = {ProcessingStatus.FAILED, ProcessingStatus.STORE_INVALID}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vericlaim.pipeline",
                                     description="Build one validated EvidenceStore per claim (VeriClaim Task 04).")
    parser.add_argument("claims", type=Path, help="claim JSON file (one claim object or a list of claims)")
    parser.add_argument("--policies", type=Path, default=DEFAULT_POLICIES_PATH, help="policy registry JSON")
    parser.add_argument("--allowed-root", type=Path, default=None, help="attachment root directory (default: data/)")
    parser.add_argument("--runs-dir", type=Path, default=None, help="output folder (default: VERICLAIM_RUNS_DIR or runs/)")
    parser.add_argument("--no-save", action="store_true", help="do not write runs/ outputs")
    parser.add_argument("--contract", action="store_true",
                        help="also run contract analysis (coverage rules + clause retrieval, Task 05)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    try:
        policies = load_policies(args.policies)
    except PolicyFileError as exc:
        print(f"setup error: {exc}", file=sys.stderr)
        return 2

    analyzer = None
    if args.contract:
        try:
            analyzer = ContractAnalyzer.default(settings)
        except ContractFileError as exc:
            print(f"setup error: {exc}", file=sys.stderr)
            return 2
    orchestrator = Orchestrator(policies=policies, settings=settings, contract_analyzer=analyzer,
                                allowed_root=args.allowed_root or DATA_DIR)
    results = orchestrator.process_file(args.claims)
    outputs = [None] * len(results) if args.no_save else save_results(results, args.runs_dir or settings.runs_dir)

    print(f"{'claim':<16} {'intake':<16} {'processing':<14} {'evid.':>5} {'miss.':>5} {'warn.':>5} {'err.':>5}  output")
    exit_code = 0
    for result, output in zip(results, outputs):
        if isinstance(output, OutputError):
            where, exit_code = f"ERROR {output}", 1
        else:
            where = "-" if output is None else display_path(output.directory)
        if result.processing_status in PROBLEM_STATUSES:
            exit_code = 1
        print(f"{result.claim_id or '(no id)':<16} {(result.intake_status or '-'):<16} "
              f"{result.processing_status.value:<14} {result.evidence_count:>5} {len(result.missing_information):>5} "
              f"{len(result.warnings):>5} {len(result.errors):>5}  {where}")
        for error in result.errors:
            print(f"    error [{error.source}] {error.code}: {error.message}")
    done = sum(r.processing_status not in PROBLEM_STATUSES for r in results)
    print(f"{done}/{len(results)} claim(s) processed; fraud and consistency not assessed yet (analysis_complete=false)")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
