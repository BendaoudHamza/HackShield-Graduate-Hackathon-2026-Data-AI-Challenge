"""CLI demo script: runs VeriClaim on sample-claim and all 4 synthetic-dataset cases."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from vericlaim.config import get_settings
from vericlaim.orchestrator import process_claim


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Use the local rules for every case.")
    args = parser.parse_args()
    settings = get_settings()
    if args.offline:
        settings = replace(settings, gemini_api_key="", offline=True)
    contract_path = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
    results_dir = ROOT / "results"
    results_dir.mkdir(exist_ok=True)

    print("=" * 72)
    print(f"VeriClaim Demo | Mode: {'Gemini (' + settings.gemini_model + ')' if settings.has_gemini_key else 'Deterministe local (ajoute GEMINI_API_KEY dans .env)'}")
    print("=" * 72)

    # 1. Sample claim
    sample_dir = ROOT / "data" / "sample-claim"
    sample_claim = json.loads((sample_dir / "claim.json").read_text(encoding="utf-8"))
    sample_decision, sample_store = process_claim(
        claim_data=sample_claim,
        policy_data=sample_claim["policy"],
        base_dir=sample_dir,
        contract_md_path=contract_path,
        settings=settings,
        source_name="sample-claim/claim.json",
    )
    print(f"\n[DEMO] {sample_decision.claim_id} -> decision={sample_decision.decision} | route={sample_decision.route} | montant={sample_decision.eligible_amount_eur} EUR | fraude={sample_decision.fraud_score} ({sample_decision.fraud_risk}) | {sample_decision.latency_ms} ms")

    # 2. Synthetic dataset (4 mandatory cases)
    syn_dir = ROOT / "data" / "synthetic-dataset"
    claims = json.loads((syn_dir / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((syn_dir / "policies.json").read_text(encoding="utf-8"))}
    expected = {e["claim_id"]: e for e in json.loads((syn_dir / "expected-results.json").read_text(encoding="utf-8"))}

    all_outputs = []
    print("\n--- Resultats sur les 4 cas synthetiques obligatoires ---")
    for claim in claims:
        policy = policies[claim["policy_id"]]
        decision, store = process_claim(
            claim_data=claim,
            policy_data=policy,
            base_dir=syn_dir,
            contract_md_path=contract_path,
            settings=settings,
            source_name="synthetic-dataset/claims.json",
        )
        all_outputs.append(decision.model_dump())

        exp = expected[claim["claim_id"]]
        ok_dec = decision.decision == exp["coverage_decision"]
        ok_route = decision.route == exp["route"]
        ok_risk = decision.fraud_risk == exp["fraud_risk"]
        ok_cits = all(c in decision.citations for c in exp["required_citations"])
        status = "OK" if (ok_dec and ok_route and ok_risk and ok_cits) else "CHECK"

        print(
            f"[{status}] {decision.claim_id} | decision={decision.decision} (attendu: {exp['coverage_decision']}) "
            f"| route={decision.route} | fraude={decision.fraud_score} ({decision.fraud_risk}) "
            f"| citations={decision.citations} | {decision.latency_ms} ms"
        )

        # Save CLM-SYN-001 as results/example-decision.json per RESULTS_EXPECTATIONS.md
        if decision.claim_id == "CLM-SYN-001":
            (results_dir / "example-decision.json").write_text(
                json.dumps(decision.model_dump(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            (results_dir / "example-evidence-store.json").write_text(
                json.dumps(store.to_contract_dict(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    (results_dir / "synthetic-benchmark.json").write_text(
        json.dumps(all_outputs, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nFichiers generes dans : {results_dir}")
    print("  - results/example-decision.json")
    print("  - results/example-evidence-store.json")
    print("  - results/synthetic-benchmark.json")


if __name__ == "__main__":
    main()
