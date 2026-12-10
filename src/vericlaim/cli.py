"""Typer CLI for running VeriClaim demos, synthetic tests, evaluation, API, and Next.js UI."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from vericlaim.config import Settings, get_settings
from vericlaim.eval import EvaluationRunner, VehideEvaluator
from vericlaim.ingestion import load_claim_file, load_synthetic_dataset
from vericlaim.llm import probe_freellmapi
from vericlaim.orchestrator import VeriClaimOrchestrator

app = typer.Typer(help="VeriClaim CLI — Team Nexora-Ai")
console = Console()


def _resolve_settings(offline: bool) -> Settings:
    settings = get_settings()
    if offline:
        return settings.model_copy(update={"offline_mode": True})
    return settings


@app.command("run-demo")
def run_demo(
    offline: bool = typer.Option(False, "--offline", help="Force deterministic offline mode."),
    output: Path | None = typer.Option(None, "--output", help="Optional JSON output file."),
) -> None:
    """Run the pipeline on data/sample-claim/claim.json (CLM-DEMO-001)."""
    settings = _resolve_settings(offline)
    bundle = load_claim_file(settings.sample_claim_path, settings)
    orchestrator = VeriClaimOrchestrator(settings=settings, persist=True)
    result = asyncio.run(orchestrator.process_bundle(bundle))
    console.print_json(result.decision.model_dump_json(indent=2))
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(result.decision.model_dump_json(indent=2), encoding="utf-8")


@app.command("run-synthetic")
def run_synthetic(
    offline: bool = typer.Option(False, "--offline", help="Force deterministic offline mode."),
    write_example: bool = typer.Option(
        False,
        "--write-example",
        help="Write CLM-SYN-001 output to results/example-decision.json.",
    ),
) -> None:
    """Run all 4 mandatory synthetic-dataset cases (CLM-SYN-001..004)."""
    settings = _resolve_settings(offline)
    bundles = load_synthetic_dataset(settings.synthetic_dir)
    orchestrator = VeriClaimOrchestrator(settings=settings, persist=True)

    table = Table(title="VeriClaim Synthetic Cases (CLM-SYN-001..004)")
    table.add_column("Claim ID")
    table.add_column("Decision")
    table.add_column("Route")
    table.add_column("Fraud")
    table.add_column("Citations")
    table.add_column("Valid")

    for bundle in bundles:
        res = asyncio.run(orchestrator.process_bundle(bundle))
        d = res.decision
        table.add_row(
            d.claim_id,
            d.decision.value,
            d.route.value,
            f"{d.fraud_score:.2f} ({d.fraud_risk.value})",
            ", ".join(d.citations),
            str(bool(res.citation_validation and res.citation_validation.valid)),
        )
        if write_example and d.claim_id == "CLM-SYN-001":
            out_path = settings.results_dir / "example-decision.json"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(d.model_dump_json(indent=2), encoding="utf-8")

    console.print(table)


@app.command("eval")
def run_eval(
    offline: bool = typer.Option(False, "--offline", help="Force deterministic offline mode."),
    export: bool = typer.Option(
        True, "--export/--no-export", help="Export JSON + PDF report to results/."
    ),
) -> None:
    """Execute synthetic + held-out + perturbation + adversarial evaluation benchmark."""
    settings = _resolve_settings(offline)
    runner = EvaluationRunner(settings=settings)
    report = asyncio.run(runner.run(export_artifacts=export))
    console.print_json(json.dumps(report["summary"], indent=2))


@app.command("serve-api")
def serve_api(
    host: str = typer.Option("127.0.0.1", help="Bind host."),
    port: int = typer.Option(8000, help="Bind port."),
) -> None:
    """Start FastAPI REST backend (and serve built Next.js UI at '/' if built)."""
    uvicorn.run("vericlaim.api.app:app", host=host, port=port, reload=False)


@app.command("serve-ui")
def serve_ui(
    port: int = typer.Option(3000, help="Next.js dev server port."),
) -> None:
    """Launch Next.js + TypeScript + Tailwind CSS development server."""
    settings = get_settings()
    frontend_dir = settings.project_root / "frontend"
    subprocess.run(
        ["npm", "run", "dev", "--", "-p", str(port)],
        cwd=str(frontend_dir),
        check=True,
    )


@app.command("eval-vehide")
def eval_vehide(
    vehide_dir: Path | None = typer.Option(None, "--dir", help="Path to local VehiDE folder."),
    limit: int = typer.Option(30, "--limit", help="Max images to evaluate (0 for all in split)."),
    split: str = typer.Option("test", "--split", help="VehiDE split: val, test, or all."),
    negative_dir: Path | None = typer.Option(
        None, "--negative-dir", help="Optional undamaged negative-controls directory."
    ),
    include_negatives: bool = typer.Option(
        True, "--negatives/--no-negatives", help="Evaluate undamaged negative controls too."
    ),
    export: bool = typer.Option(
        False, "--export/--no-export", help="Export results/vision_eval_report.{json,md}."
    ),
    offline: bool = typer.Option(False, "--offline", help="Force deterministic offline mode."),
) -> None:
    """Evaluate ImageDamageSpecialist on local VehiDE VIA annotations & clean controls."""
    settings = _resolve_settings(offline)
    evaluator = VehideEvaluator(settings=settings)
    result = asyncio.run(
        evaluator.evaluate(
            vehide_dir=vehide_dir,
            limit=limit,
            split=split,
            negative_dir=negative_dir,
            include_negative_controls=include_negatives,
            export_artifacts=export,
        )
    )
    summary = {k: v for k, v in result.items() if k != "samples"}
    if isinstance(summary.get("negative_controls"), dict):
        summary["negative_controls"] = {
            k: v for k, v in summary["negative_controls"].items() if k != "samples"
        }
    console.print_json(json.dumps(summary, indent=2))


@app.command("probe-llm")
def probe_llm() -> None:
    """Probe the configured FreeLLMAPI gateway (/livez, /readyz, /v1/models)."""
    settings = get_settings()
    target = settings.effective_api_base or settings.freellmapi_url
    status_out = asyncio.run(probe_freellmapi(target, api_key=settings.llm_api_key))
    console.print_json(status_out.model_dump_json(indent=2))


if __name__ == "__main__":
    app()
