"""Command-line interface for VeriClaim (Team blackrock)."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

import uvicorn

from vericlaim.config import Settings
from vericlaim.orchestrator import ClaimOrchestrator, load_synthetic_cases
from vericlaim.schemas import ClaimInput
from vericlaim.vision.vehide import train_and_evaluate_vehide


async def _run_demo(settings: Settings) -> None:
    orchestrator = ClaimOrchestrator(settings)
    cases = load_synthetic_cases(settings.repo_root)
    settings.results_dir.mkdir(parents=True, exist_ok=True)

    summaries = []
    for claim, pol in cases:
        res = await orchestrator.process_claim(claim, pol)
        summaries.append(res.model_dump(mode="json"))
        if res.claim_id == "CLM-SYN-001":
            (settings.results_dir / "example-decision.json").write_text(
                json.dumps(res.to_compact_summary(), indent=2),
                encoding="utf-8",
            )
        print(
            f"{res.claim_id}: decision={res.decision}, route={res.route}, "
            f"fraud={res.fraud_score:.2f} ({res.fraud_risk}), "
            f"eligible={res.eligible_amount_eur}, citations={res.citations}, "
            f"valid_cites={res.citation_validation.valid if res.citation_validation else False}, "
            f"latency={res.total_latency_ms:.1f}ms"
        )

    (settings.results_dir / "synthetic-results.json").write_text(
        json.dumps(summaries, indent=2),
        encoding="utf-8",
    )


async def _run_single_claim(settings: Settings, claim_path: Path) -> None:
    raw = json.loads(claim_path.read_text(encoding="utf-8"))
    if "base_dir" not in raw:
        raw["base_dir"] = str(claim_path.parent)
    claim = ClaimInput.model_validate(raw)
    orchestrator = ClaimOrchestrator(settings)
    res = await orchestrator.process_claim(claim)
    print(json.dumps(res.model_dump(mode="json"), indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="vericlaim", description="VeriClaim CLI (Team blackrock)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("demo", help="Run sample and official synthetic claims and save results/example-decision.json")

    proc_p = sub.add_parser("process", help="Process a single claim JSON file")
    proc_p.add_argument("claim_json", type=Path, help="Path to claim JSON file")

    tv_p = sub.add_parser("train-vision", help="Train and evaluate VehiDE vision damage model")
    tv_p.add_argument("--train-limit", type=int, default=1600)
    tv_p.add_argument("--val-limit", type=int, default=600)

    ev_p = sub.add_parser("evaluate", help="Run held-out 50-claim benchmark, perturbations, and generate charts")
    ev_p.add_argument("--n-claims", type=int, default=50)

    srv_p = sub.add_parser("serve", help="Start FastAPI portal server")
    srv_p.add_argument("--host", default="127.0.0.1")
    srv_p.add_argument("--port", type=int, default=8000)

    args = parser.parse_args()
    settings = Settings.from_env()

    if args.command == "demo":
        asyncio.run(_run_demo(settings))
    elif args.command == "process":
        asyncio.run(_run_single_claim(settings, args.claim_json))
    elif args.command == "train-vision":
        metrics = train_and_evaluate_vehide(
            settings.vehide_dir,
            settings.vehide_model_path,
            settings.results_dir / "vehide-eval.json",
            max_train_images=args.train_limit,
            max_val_images=args.val_limit,
        )
        print(json.dumps({k: v for k, v in metrics.items() if k != "region_classification_report"}, indent=2))
    elif args.command == "evaluate":
        from vericlaim.eval.benchmark import run_full_evaluation

        asyncio.run(run_full_evaluation(settings, n_claims=args.n_claims))
    elif args.command == "serve":
        uvicorn.run("vericlaim.api:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
