"""Command line interface.

    vericlaim run --claims data/synthetic-dataset/claims.json --policies data/synthetic-dataset/policies.json \
                  --out results/cases
    vericlaim arbitrate results/cases/CLM-SYN-001/evidence_store.json     # blind: decides from the JSON only
    vericlaim validate results/cases/CLM-SYN-001/decision.json results/cases/CLM-SYN-001/evidence_store.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _cmd_run(args) -> int:
    from vericlaim.orchestrator import RunConfig, run_batch

    if not Path(args.claims).is_file():
        print(f"error: claims file not found: {args.claims}", file=sys.stderr)
        return 2
    cfg = RunConfig(use_detector=not args.no_vision, duplicate_signal=args.duplicate_signal, llm=args.llm == "on")
    results = run_batch(args.claims, args.policies, args.out, cfg, args.contract)
    print(f"{'claim':<16}{'decision':<14}{'route':<14}{'fraud':>7}  {'risk':<8}{'eligible':>9}  citations")
    for r in results:
        d = r.decision
        elig = f"{d.eligible_amount_eur:g}" if d.eligible_amount_eur is not None else "-"
        flag = "" if r.validation.valid else "  [REJECTED -> human review]"
        clauses = [c for c in d.citations if c.startswith("C-")]
        print(f"{d.claim_id:<16}{d.decision:<14}{d.route:<14}{d.fraud_score:>7.2f}  {d.fraud_risk:<8}{elig:>9}  "
              f"{','.join(clauses) or '-'}{flag}")
    if args.out:
        print(f"\noutputs written to {args.out}")
    return 0


def _cmd_arbitrate(args) -> int:
    from vericlaim.arbiter.arbiter import arbitrate
    from vericlaim.models import EvidenceStore

    store = EvidenceStore.model_validate_json(Path(args.store).read_text(encoding="utf-8"))
    print(arbitrate(store).model_dump_json(indent=2))
    return 0


def _cmd_validate(args) -> int:
    from vericlaim.citations.validator import validate_decision
    from vericlaim.contract.index import ContractIndex
    from vericlaim.models import Decision, EvidenceStore

    decision = Decision.model_validate_json(Path(args.decision).read_text(encoding="utf-8"))
    store = EvidenceStore.model_validate_json(Path(args.store).read_text(encoding="utf-8"))
    index = ContractIndex(args.contract) if args.contract else ContractIndex()
    report = validate_decision(decision, store, index)
    print(json.dumps({"valid": report.valid, "checks": report.checks, "errors": report.errors}, indent=2))
    return 0 if report.valid else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vericlaim", description="Explainable, traceable auto-claim triage.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="process a claims file")
    r.add_argument("--claims", required=True)
    r.add_argument("--policies")
    r.add_argument("--out")
    r.add_argument("--contract", help="contract markdown (default: the kit's synthetic auto policy)")
    r.add_argument("--llm", choices=["off", "on"], default="off")
    r.add_argument("--no-vision", action="store_true", help="do not load the damage detector")
    r.add_argument("--duplicate-signal", action="store_true", help="enable the cross-claim duplicate-file signal")
    r.set_defaults(func=_cmd_run)
    a = sub.add_parser("arbitrate", help="run the blind arbiter on an EvidenceStore JSON")
    a.add_argument("store")
    a.set_defaults(func=_cmd_arbitrate)
    v = sub.add_parser("validate", help="validate a decision's citations against its EvidenceStore")
    v.add_argument("decision")
    v.add_argument("store")
    v.add_argument("--contract")
    v.set_defaults(func=_cmd_validate)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
