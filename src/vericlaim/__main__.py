"""Command-line entry point."""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from vericlaim import __version__
from vericlaim.config import load_settings
from vericlaim.evaluation.harness import run_perturbations, run_synthetic_suite
from vericlaim.evaluation.report import write_results
from vericlaim.ingest.policy import PolicyBook
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry

DEFAULT_DATA_DIR = Path("data/synthetic-dataset")
DEFAULT_SAMPLE_CLAIM = Path("data/sample-claim")


def _build_pipeline(data_dir: Path) -> Pipeline:
    registry = load_clause_registry(
        data_dir / "contracts" / "auto-policy-synthetic.md"
    )
    policy_book = PolicyBook.from_json(data_dir / "policies.json")
    return Pipeline(registry, policy_book, load_settings())


def _run(args: argparse.Namespace) -> int:
    pipeline = _build_pipeline(Path(args.data_dir))
    result = pipeline.run_sync(Path(args.claim))
    payload = result.decision.model_dump_json(indent=2)
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(payload + "\n", encoding="utf-8")
        print(f"decision written to {output}")
    else:
        print(payload)
    return 0


def _eval(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    pipeline = _build_pipeline(data_dir)
    outcomes = run_synthetic_suite(pipeline, data_dir)
    work_dir = Path(tempfile.mkdtemp(prefix="vericlaim-eval-"))
    perturbations = run_perturbations(
        pipeline, DEFAULT_SAMPLE_CLAIM, data_dir, work_dir
    )
    metrics_path = write_results(outcomes, perturbations, Path(args.results))
    matched = sum(1 for outcome in outcomes if outcome.matches)
    passed = sum(1 for perturbation in perturbations if perturbation.passed)
    print(f"synthetic cases: {matched}/{len(outcomes)} match expected")
    print(f"perturbations: {passed}/{len(perturbations)} pass")
    print(f"metrics written to {metrics_path}")
    return (
        0
        if matched == len(outcomes) and passed == len(perturbations)
        else 1
    )


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    from vericlaim.api import create_app

    pipeline = _build_pipeline(Path(args.data_dir))
    uvicorn.run(create_app(pipeline), host=args.host, port=args.port)
    return 0


def _demo(args: argparse.Namespace) -> int:
    import subprocess
    import sys

    return subprocess.call(
        [sys.executable, "-m", "streamlit", "run", "demo/app.py"]
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vericlaim",
        description="Automobile claim triage with explainable, traceable decisions.",
    )
    parser.add_argument("--version", action="version", version=f"vericlaim {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run", help="process one claim folder")
    run_parser.add_argument("claim", help="path to the claim folder")
    run_parser.add_argument("--out", help="write the decision JSON to this file")
    run_parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    run_parser.set_defaults(handler=_run)

    eval_parser = subparsers.add_parser("eval", help="run the evaluation suites")
    eval_parser.add_argument("--results", default="results")
    eval_parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    eval_parser.set_defaults(handler=_eval)

    serve_parser = subparsers.add_parser("serve", help="run the HTTP API")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    serve_parser.set_defaults(handler=_serve)

    demo_parser = subparsers.add_parser("demo", help="run the review portal")
    demo_parser.set_defaults(handler=_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 0
    return int(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
