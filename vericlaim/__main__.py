"""VeriClaim command line.

    python -m vericlaim run <claims.json> [pipeline options]       # = python -m vericlaim.pipeline
    python -m vericlaim eval [evaluation options]                  # = python -m vericlaim.eval
    python -m vericlaim perturb <claim> [perturbations] [options]

``perturb`` runs one claim twice through the full pipeline, unchanged
(baseline) and perturbed, and prints both decisions with the ARCHITECTURE.md
error states. ``<claim>`` is a claim id from ``--claims`` (default: the
synthetic dataset) or a path to a claim file holding one claim. Examples:

    python -m vericlaim perturb CLM-SYN-001 --swap-estimate backdated
    python -m vericlaim perturb CLM-SYN-001 --shift-date +8d
    python -m vericlaim perturb CLM-SYN-001 --drop estimate
    python -m vericlaim perturb CLM-SYN-001 --corrupt estimate
    python -m vericlaim perturb CLM-SYN-001 --swap-image front-bumper
    python -m vericlaim perturb CLM-SYN-001 --inject-fake-citation irrelevant

Outputs go to ``<runs>/perturb/<claim_id>/{baseline,perturbed}/`` unless
``--no-save``. Exit code: 0 done; 1 an output could not be written; 2 setup
error (unknown claim, invalid perturbation, unreadable policy registry).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from vericlaim.config import DATA_DIR, get_settings
from vericlaim.contract import ContractAnalyzer, ContractFileError
from vericlaim.intake import DEFAULT_POLICIES_PATH, ClaimFileError, PolicyFileError, load_claim_file, load_policies
from vericlaim.intake.loader import display_path
from vericlaim.models.processing import ProcessingResult
from vericlaim.perturb import (
    ESTIMATE_SWAPS,
    IMAGE_SWAPS,
    INJECTIONS,
    TARGETS,
    Perturbation,
    PerturbationError,
    PerturbationRun,
    perturb_claim,
)
from vericlaim.pipeline import Orchestrator, OutputError, save_result

DEFAULT_CLAIMS = DATA_DIR / "synthetic-dataset" / "claims.json"


def _find_claim(claim: str, claims_file: Path):
    """(raw claim, base dir) for a claim id in ``claims_file`` or a claim file path."""
    path = Path(claim)
    if path.suffix.lower() == ".json" and path.is_file():
        raw_claims = load_claim_file(path)
        if len(raw_claims) != 1:
            raise PerturbationError(f"{display_path(path)} holds {len(raw_claims)} claims; pass a claim id "
                                    "with --claims instead")
        return raw_claims[0]
    for raw in load_claim_file(claims_file):
        if isinstance(raw.data, dict) and raw.data.get("claim_id") == claim:
            return raw
    raise PerturbationError(f"claim {claim!r} not found in {display_path(claims_file)}")


def _verdict(result: ProcessingResult) -> dict[str, str]:
    decision = result.decision
    rejected = result.rejected_decision
    shown = decision or (rejected and rejected.decision) or {}
    get = (lambda key: getattr(decision, key)) if decision else (lambda key: shown.get(key) if shown else None)
    amount = get("eligible_amount_eur")
    states = ", ".join(s.value for s in result.error_states) or "(none)"
    return {
        "processing": result.processing_status.value,
        "decision status": result.decision_status.value,
        "decision": ("rejected: " if rejected else "") + str(get("decision") or "-"),
        "route": str(get("route") or "-"),
        "fraud risk": str(get("fraud_risk") or "-"),
        "fraud score": "-" if get("fraud_score") is None else f"{get('fraud_score'):.2f}",
        "amount (EUR)": "-" if amount is None else f"{amount:g}",
        "evidences": str(result.evidence_count),
        "error states": states,
    }


def _print_run(run: PerturbationRun) -> None:
    print(f"Perturbation of {run.claim_id or '(no id)'}:")
    for line in run.applied:
        print(f"  - {line}")
    before, after = _verdict(run.baseline), _verdict(run.perturbed)
    print(f"\n{'':<16} {'baseline':<28} perturbed")
    for key in before:
        marker = "" if before[key] == after[key] else "   <- changed"
        print(f"{key:<16} {before[key]:<28} {after[key]}{marker}")
    kept, lost = run.kept_evidence()
    print(f"\nForm/policy evidence kept: {len(kept)}/{len(kept) + len(lost)}"
          + (f" (lost: {', '.join(lost)})" if lost else ""))
    for error in run.perturbed.errors:
        print(f"  error [{error.source}] {error.code}: {error.message}")
    print(f"Error states raised by the perturbation: "
          f"{', '.join(s.value for s in run.perturbed.error_states if s not in run.baseline.error_states) or '(none)'}")


def _save(run: PerturbationRun, runs_dir: Path) -> Path:
    folder = runs_dir / "perturb" / (run.claim_id or "claim").replace("/", "_")
    save_result(run.baseline, folder, dir_name="baseline")
    return save_result(run.perturbed, folder, dir_name="perturbed").directory


def _summary(run: PerturbationRun) -> dict:
    return {"claim_id": run.claim_id, "applied": run.applied, "injected_citation": run.injected_citation,
            "baseline": _verdict(run.baseline), "perturbed": _verdict(run.perturbed),
            "perturbed_error_states": [s.value for s in run.perturbed.error_states],
            "evidence_kept": run.kept_evidence()[0], "evidence_lost": run.kept_evidence()[1]}


def perturb_main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vericlaim perturb",
                                     description="Run one claim unchanged and perturbed; compare the decisions.")
    parser.add_argument("claim", help="claim id (looked up in --claims) or a claim JSON file with one claim")
    parser.add_argument("--claims", type=Path, default=DEFAULT_CLAIMS, help="claim file for a claim id")
    parser.add_argument("--policies", type=Path, default=DEFAULT_POLICIES_PATH, help="policy registry JSON")
    parser.add_argument("--allowed-root", type=Path, default=None,
                        help="attachments are only copied from inside this directory (default: data/)")
    parser.add_argument("--drop", action="append", choices=TARGETS, default=[], help="remove the estimate or photo")
    parser.add_argument("--shift-date", help="move the incident date: +8d, -3d, or an ISO date")
    parser.add_argument("--corrupt", action="append", choices=TARGETS, default=[],
                        help="replace the estimate (truncated PDF) or photo (malformed SVG)")
    parser.add_argument("--swap-estimate", choices=sorted(ESTIMATE_SWAPS), help="replace the estimate with a fixture")
    parser.add_argument("--swap-image", choices=sorted(IMAGE_SWAPS), help="replace the photo(s) with a sample SVG")
    parser.add_argument("--inject-fake-citation", nargs="?", const="fabricated", choices=INJECTIONS,
                        help="add a fabricated (default) or irrelevant real id to the decision's citations")
    parser.add_argument("--runs-dir", type=Path, default=None,
                        help="output root (default: VERICLAIM_RUNS_DIR or runs/)")
    parser.add_argument("--no-save", action="store_true", help="do not write outputs")
    parser.add_argument("--json", type=Path, default=None, help="also write the comparison as JSON")
    parser.add_argument("-v", "--verbose", action="store_true", help="log every pipeline step")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")

    settings = get_settings()
    try:
        perturbation = Perturbation(drop=tuple(args.drop), shift_date=args.shift_date, corrupt=tuple(args.corrupt),
                                    swap_estimate=args.swap_estimate, swap_image=args.swap_image,
                                    inject_citation=args.inject_fake_citation)
        if perturbation.empty:
            raise PerturbationError("no perturbation requested (see --help)")
        raw = _find_claim(args.claim, args.claims)
        policies = load_policies(args.policies)
        analyzer = ContractAnalyzer.default(settings)
        run = perturb_claim(raw.data, raw.base_dir, perturbation, allowed_root=args.allowed_root or DATA_DIR,
                            orchestrator=lambda root: Orchestrator.full(policies=policies, settings=settings,
                                                                        contract_analyzer=analyzer, allowed_root=root))
    except (PerturbationError, ClaimFileError, PolicyFileError, ContractFileError) as exc:
        print(f"setup error: {exc}", file=sys.stderr)
        return 2

    _print_run(run)
    exit_code = 0
    if not args.no_save:
        try:
            print(f"Saved: {display_path(_save(run, args.runs_dir or settings.runs_dir))}")
        except OutputError as exc:
            print(f"output error: {exc}", file=sys.stderr)
            exit_code = 1
    if args.json:
        args.json.write_text(json.dumps(_summary(run), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return exit_code


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    commands = ("run", "eval", "perturb")
    if not argv or argv[0] not in commands:
        print(__doc__.strip(), file=sys.stderr if argv else sys.stdout)
        return 0 if not argv or argv[0] in ("-h", "--help") else 2
    command, rest = argv[0], argv[1:]
    if command == "run":
        from vericlaim.pipeline.__main__ import main as pipeline_main
        return pipeline_main(rest)
    if command == "eval":
        from vericlaim.eval.__main__ import main as eval_main
        return eval_main(rest)
    return perturb_main(rest)


if __name__ == "__main__":
    sys.exit(main())
