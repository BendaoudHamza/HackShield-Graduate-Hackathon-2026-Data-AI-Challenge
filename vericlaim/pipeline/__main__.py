"""Command line: process a claim file and write ``runs/<claim_id>/`` outputs.

    python -m vericlaim.pipeline claims.json [--policies FILE] [--allowed-root DIR] [--runs-dir DIR] [--no-save]
                                             [--extract-only [--contract]] [-v]

By default the full pipeline runs (Task 09): extraction with the image agent,
contract analysis, consistency, fraud, the blind adjudicator and the citation
validator. Each claim gets ``evidence-store.json``, ``result.json`` and
``decision.json`` (or ``decision.rejected.json`` when a citation is invalid).

``--extract-only`` stops at the validated EvidenceStore (Task 04 behaviour,
provisional fraud and consistency blocks); add ``--contract`` to include the
contract analysis in that mode.

Exit code: 0 when every claim was processed (completed, partial or rejected as
invalid input) and saved; 1 when a claim failed, its store was invalid, its
decision was rejected or refused, or an output could not be written; 2 on a
setup error (e.g. unreadable policy registry or contract). Works offline; no
API key is needed.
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
from vericlaim.models.processing import DecisionStatus, ProcessingStatus
from vericlaim.pipeline.orchestrator import Orchestrator
from vericlaim.pipeline.output import OutputError, save_results

PROBLEM_STATUSES = {ProcessingStatus.FAILED, ProcessingStatus.STORE_INVALID}
PROBLEM_DECISIONS = {DecisionStatus.CITATION_INVALID, DecisionStatus.REFUSED}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vericlaim.pipeline",
                                     description="Process claims end to end: evidence, analysis, decision (VeriClaim).")
    parser.add_argument("claims", type=Path, help="claim JSON file (one claim object or a list of claims)")
    parser.add_argument("--policies", type=Path, default=DEFAULT_POLICIES_PATH, help="policy registry JSON")
    parser.add_argument("--allowed-root", type=Path, default=None, help="attachment root directory (default: data/)")
    parser.add_argument("--runs-dir", type=Path, default=None, help="output folder (default: VERICLAIM_RUNS_DIR or runs/)")
    parser.add_argument("--no-save", action="store_true", help="do not write runs/ outputs")
    parser.add_argument("--extract-only", action="store_true",
                        help="stop at the validated EvidenceStore: no image agent, analysis or decision (Task 04)")
    parser.add_argument("--contract", action="store_true",
                        help="with --extract-only, also run the contract analysis (always on in the full pipeline)")
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    allowed_root = args.allowed_root or DATA_DIR
    try:
        policies = load_policies(args.policies)
        if args.extract_only:
            analyzer = ContractAnalyzer.default(settings) if args.contract else None
            orchestrator = Orchestrator(policies=policies, settings=settings, contract_analyzer=analyzer,
                                        allowed_root=allowed_root)
        else:
            orchestrator = Orchestrator.full(policies=policies, settings=settings, allowed_root=allowed_root)
    except (PolicyFileError, ContractFileError) as exc:
        print(f"setup error: {exc}", file=sys.stderr)
        return 2
    results = orchestrator.process_file(args.claims)
    outputs = [None] * len(results) if args.no_save else save_results(results, args.runs_dir or settings.runs_dir)

    print(f"{'claim':<16} {'intake':<16} {'processing':<14} {'evid.':>5} {'miss.':>5} {'warn.':>5} {'err.':>5}  "
          f"{'decision':<13} {'route':<13} {'risk':<8} {'amount':>8}  output")
    exit_code = 0
    for result, output in zip(results, outputs):
        if isinstance(output, OutputError):
            where, exit_code = f"ERROR {output}", 1
        else:
            where = "-" if output is None else display_path(output.directory)
        if result.processing_status in PROBLEM_STATUSES or result.decision_status in PROBLEM_DECISIONS:
            exit_code = 1
        decision = result.decision
        if decision is not None:
            amount = "-" if decision.eligible_amount_eur is None else f"{decision.eligible_amount_eur:g}"
            verdict = (f"{decision.decision.value:<13} {decision.route.value:<13} "
                       f"{decision.fraud_risk.value:<8} {amount:>8}")
        else:
            verdict = f"{result.decision_status.value:<13} {'-':<13} {'-':<8} {'-':>8}"
        print(f"{result.claim_id or '(no id)':<16} {(result.intake_status or '-'):<16} "
              f"{result.processing_status.value:<14} {result.evidence_count:>5} {len(result.missing_information):>5} "
              f"{len(result.warnings):>5} {len(result.errors):>5}  {verdict}  {where}")
        for error in result.errors:
            print(f"    error [{error.source}] {error.code}: {error.message}")
    done = sum(r.processing_status not in PROBLEM_STATUSES for r in results)
    decided = sum(r.decision_status == DecisionStatus.DECIDED for r in results)
    if args.extract_only:
        print(f"{done}/{len(results)} claim(s) processed; extract only: fraud and consistency not assessed "
              "(analysis_complete=false)")
    else:
        print(f"{done}/{len(results)} claim(s) processed; {decided} decided with valid citations")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
