"""Command-line interface for running VeriClaim on single claims or the evaluation suite."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from vericlaim.evaluation.runner import run_full_evaluation
from vericlaim.orchestrator import VeriClaimOrchestrator


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VeriClaim CLI (Squad leekan)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_claim = sub.add_parser("run-claim", help="Process a single claim JSON file")
    p_claim.add_argument("claim_json", type=Path, help="Path to claim.json")

    sub.add_parser("evaluate", help="Run official synthetic + VehiDE + perturbation evaluation")

    args = parser.parse_args(argv)

    if args.command == "run-claim":
        orch = VeriClaimOrchestrator()
        store, decision = orch.process_claim_file(args.claim_json)
        print(
            json.dumps(
                {
                    "evidence_store": store.to_contract_dict(),
                    "decision": decision.model_dump(mode="json"),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "evaluate":
        summary = run_full_evaluation(write_outputs=True)
        print(json.dumps(summary["combined_metrics"], indent=2))
        print("\nOfficial Cases:")
        for rec in summary["official_cases"]:
            print(
                f"  {rec['claim_id']}: decision={rec['decision']} route={rec['route']} "
                f"fraud={rec['fraud_score']} eligible={rec['eligible_amount_eur']} EUR "
                f"citations={rec['citations']}"
            )
        if summary.get("vehide_heldout_cases"):
            print("\nVehiDE Multimodal Real-Photo Cases:")
            for rec in summary["vehide_heldout_cases"]:
                print(
                    f"  {rec['claim_id']} (gt={rec['vehide_gt_class']} -> pred={rec['vision_predicted_classes']}): "
                    f"decision={rec['decision']} route={rec['route']} fraud={rec['fraud_score']}"
                )
        print("\nPerturbation Checks:")
        for p in summary["perturbation_tests"]:
            print(f"  {p['test_id']}: passed={p['passed']}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
