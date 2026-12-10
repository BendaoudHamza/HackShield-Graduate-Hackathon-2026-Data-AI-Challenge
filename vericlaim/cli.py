"""Command line: `python -m vericlaim run ...` and `python -m vericlaim run-all`."""

import json
import shutil
from pathlib import Path
from typing import Annotated, Any

import typer

from vericlaim import APP_NAME
from vericlaim.config import REPO_ROOT, RESULTS_DIR, SYNTHETIC_CLAIMS, SYNTHETIC_EXPECTED
from vericlaim.orchestrator import PipelineResult, run_claim

app = typer.Typer(
    add_completion=False, no_args_is_help=True, help=f"{APP_NAME}: explainable claim decisions."
)

OutOption = Annotated[Path, typer.Option("--out", help="Output root directory.")]
LlmOption = Annotated[
    bool,
    typer.Option(
        "--llm",
        help="Also write a natural-language explanation with the local LLM (Ollama, CPU by default). "
        "Optional: never changes the decision. Same as VERICLAIM_LLM=ollama.",
    ),
]


def _summary(result: PipelineResult) -> str:
    d = result.decision
    amount = f"{d.eligible_amount_eur:g} EUR" if d.eligible_amount_eur is not None else "-"
    lines = [
        f"claim       {d.claim_id}",
        f"decision    {d.decision}  (rule {d.rule_fired})",
        f"route       {d.route}",
        f"fraud       {d.fraud_risk}  score {d.fraud_score:.2f}  signals {[s.name for s in d.fraud_signals]}",
        f"eligible    {amount}",
        f"confidence  {d.confidence:.2f}",
        f"citations   {', '.join(d.citations)}",
        f"errors      {', '.join(d.error_states) or '-'}",
        f"explanation {d.explanation}",
    ]
    w = result.writer
    if w is not None and w.enabled:
        lines.append(
            f"llm writer  {w.outcome} ({w.model}, {w.regenerations} regeneration(s), "
            f"{w.latency_ms / 1000:.1f} s)" + (f": {w.reason}" if w.reason else "")
        )
    if result.out_dir:
        lines.append(f"outputs     {result.out_dir}")
    return "\n".join(lines)


@app.command()
def run(
    claim: Annotated[Path | None, typer.Option("--claim", help="Claim file (format A or B).")] = None,
    dataset: Annotated[
        Path | None, typer.Option("--dataset", help="Claims array (format B); needs --claim-id.")
    ] = None,
    claim_id: Annotated[str | None, typer.Option("--claim-id", help="Claim to select in a dataset.")] = None,
    out: OutOption = RESULTS_DIR,
    llm: LlmOption = False,
) -> None:
    """Run the pipeline on one claim and write results/<claim_id>/."""
    if (claim is None) == (dataset is None):
        raise typer.BadParameter("give exactly one of --claim or --dataset")
    if dataset is not None and claim_id is None:
        raise typer.BadParameter("--dataset needs --claim-id")
    result = run_claim(claim or dataset, claim_id=claim_id, out_root=out, llm=llm or None)  # type: ignore[arg-type]
    typer.echo(_summary(result))
    _fail_if_outputs_missing(result)


def _fail_if_outputs_missing(result: PipelineResult) -> None:
    """The decision was made but its files could not be written: say so and exit non-zero."""
    if result.out_dir is None:
        failed = [s.get("detail", "") for s in result.trace.get("steps", []) if s.get("name") == "outputs"]
        typer.echo(f"ERROR: outputs not written ({'; '.join(failed) or 'unknown reason'})", err=True)
        raise typer.Exit(code=2)


def compare(result: PipelineResult, expected: dict[str, Any]) -> dict[str, Any]:
    """Compare a decision with one expected-results.json entry."""
    d = result.decision
    required = expected.get("required_citations", [])
    checks = {
        "decision": d.decision == expected.get("coverage_decision"),
        "route": d.route == expected.get("route"),
        "fraud_risk": d.fraud_risk == expected.get("fraud_risk"),
        "citations": set(required) <= set(d.citations),
    }
    return {
        "claim_id": d.claim_id,
        "expected": expected,
        "got": {
            "decision": d.decision,
            "route": d.route,
            "fraud_risk": d.fraud_risk,
            "fraud_score": d.fraud_score,
            "eligible_amount_eur": d.eligible_amount_eur,
            "rule_fired": d.rule_fired,
            "citations": d.citations,
        },
        "checks": checks,
        "pass": all(checks.values()),
    }


def _table(rows: list[dict[str, Any]]) -> str:
    headers = [
        "claim",
        "decision (exp/got)",
        "route (exp/got)",
        "fraud (exp/got)",
        "req. cites",
        "eligible",
        "ok",
    ]
    body = []
    for r in rows:
        e, g, c = r["expected"], r["got"], r["checks"]

        def pair(exp: str, got: str, ok: bool) -> str:
            return f"{exp} / {got}" + ("" if ok else "  <-- MISMATCH")

        body.append(
            [
                r["claim_id"],
                pair(e["coverage_decision"], g["decision"], c["decision"]),
                pair(e["route"], g["route"], c["route"]),
                pair(e["fraud_risk"], f"{g['fraud_risk']} ({g['fraud_score']:.2f})", c["fraud_risk"]),
                ",".join(e["required_citations"]) + ("" if c["citations"] else " MISSING"),
                "-" if g["eligible_amount_eur"] is None else f"{g['eligible_amount_eur']:g}",
                "PASS" if r["pass"] else "FAIL",
            ]
        )
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *body, strict=False)]
    fmt = " | ".join(f"{{:<{w}}}" for w in widths)
    sep = "-+-".join("-" * w for w in widths)
    return "\n".join([fmt.format(*headers), sep, *(fmt.format(*row) for row in body)])


@app.command()
def evaluate(
    hidden: Annotated[
        list[Path] | None,
        typer.Option("--hidden", help="Hidden split folder (repeatable). Default: v1 and v2."),
    ] = None,
    out: OutOption = RESULTS_DIR,
    limit: Annotated[
        int | None, typer.Option("--limit", help="Only the first N claims of each split.")
    ] = None,
    perturb: Annotated[bool, typer.Option("--perturb/--no-perturb", help="Run the perturbation set.")] = True,
) -> None:
    """Evaluate on dev, hidden v1 + v2 and perturbations; write results/metrics.{json,md} and figures."""
    import sys

    sys.path.insert(0, str(REPO_ROOT))  # the eval/ package lives next to vericlaim/
    from eval.evaluate import run_evaluation, set_name_for

    sets = {set_name_for(p): p for p in hidden} if hidden else None
    m = run_evaluation(sets, out, hidden_limit=limit, perturb=perturb)
    for name, d in m["decisions"].items():
        typer.echo(
            f"{name:10s} n={d['n']:3d}  all-fields {d['all_fields_match']:.1%}  "
            f"route {d['route_accuracy']:.1%}  invalid citations {d['invalid_citation_rate']:.1%}"
        )
    base = m.get("baseline_v1")
    if base:
        typer.echo(
            f"{'v1 (old)':10s} n={base['decisions']['n']:3d}  all-fields "
            f"{base['decisions']['all_fields_match']:.1%}  (frozen, {base['source']})"
        )
    p = m["perturbations"]
    if p["n"]:
        typer.echo(f"perturbations n={p['n']}  pass {p['pass_rate']:.1%}  usable {p['usable_rate']:.1%}")
    typer.echo(f"wrote {Path(out) / 'metrics.md'}")


@app.command("run-all")
def run_all(
    dataset: Annotated[Path, typer.Option("--dataset", help="Synthetic claims array.")] = SYNTHETIC_CLAIMS,
    expected: Annotated[Path, typer.Option("--expected", help="Expected results.")] = SYNTHETIC_EXPECTED,
    out: OutOption = RESULTS_DIR,
    llm: LlmOption = False,
) -> None:
    """Run every synthetic claim, compare with expected-results.json and write a summary."""
    expected_rows = json.loads(Path(expected).read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for exp in expected_rows:
        result = run_claim(dataset, claim_id=exp["claim_id"], out_root=out, llm=llm or None)
        _fail_if_outputs_missing(result)
        rows.append(compare(result, exp))
        if exp["claim_id"] == "CLM-SYN-001" and result.files.get("decision"):
            shutil.copyfile(result.files["decision"], Path(out) / "example-decision.json")
    passed = sum(r["pass"] for r in rows)
    summary = {"total": len(rows), "passed": passed, "failed": len(rows) - passed, "cases": rows}
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "synthetic_results.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    typer.echo(_table(rows))
    typer.echo(f"\n{passed}/{len(rows)} cases match expected-results.json")
    if passed != len(rows):
        raise typer.Exit(code=1)


@app.command()
def serve(
    port: Annotated[int, typer.Option("--port", help="Port on 127.0.0.1.")] = 8000,
    browser: Annotated[bool, typer.Option("--browser/--no-browser", help="Open the web app.")] = True,
) -> None:
    """Start the web app (Carbon front-end at /, API at /api) on 127.0.0.1 only."""
    import sys
    import threading
    import webbrowser

    import uvicorn

    sys.path.insert(0, str(REPO_ROOT))  # the api/ package lives next to vericlaim/
    from api.main import create_app

    url = f"http://127.0.0.1:{port}/"
    typer.echo(f"{APP_NAME} web app: {url}  (API docs: {url}api/docs). Local only; Ctrl+C to stop.")
    if browser:
        threading.Timer(2.0, webbrowser.open, args=(url,)).start()
    uvicorn.run(create_app(warm_vision=True), host="127.0.0.1", port=port, log_level="warning")
