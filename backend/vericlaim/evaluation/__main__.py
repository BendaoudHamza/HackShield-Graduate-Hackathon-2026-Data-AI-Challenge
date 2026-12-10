"""Command line of the evaluation.

Examples::

    python -m vericlaim.evaluation generate                  # (re)write eval/dev and eval/hidden
    python -m vericlaim.evaluation run --split hidden        # deterministic run (no LLM, BM25)
    python -m vericlaim.evaluation run --split hidden --llm  # with the configured LLM (costs)
    python -m vericlaim.evaluation run --split hidden --fault document_down
    python -m vericlaim.evaluation all                       # every split and every fault
    python -m vericlaim.evaluation adversarial               # injection, out-of-domain, fairness
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from vericlaim.config import REPO_ROOT, Settings
from vericlaim.evaluation.generator import DEFAULT_MIX, generate_cases, write_split
from vericlaim.evaluation.report import render_markdown
from vericlaim.evaluation.runner import (
    FAULTS,
    EvalReport,
    Fault,
    build_pipeline,
    evaluate,
    make_report,
    report_stem,
)

EVAL_DIR = REPO_ROOT / "eval"
RESULTS_DIR = REPO_ROOT / "results"

#: Split name -> (seed, mix). The hidden split is generated with a seed never used in development.
SPLITS: dict[str, tuple[int, dict[str, int]]] = {
    "dev": (7, dict.fromkeys(DEFAULT_MIX, 2)),
    "hidden": (2026, DEFAULT_MIX),
}


def split_dir(split: str) -> Path:
    """Folder of a split; ``reference`` is the kit's synthetic dataset."""
    if split == "reference":
        return REPO_ROOT / "data" / "synthetic-dataset"
    return EVAL_DIR / split


def generate(splits: list[str]) -> None:
    for split in splits:
        seed, mix = SPLITS[split]
        cases = generate_cases(seed, mix, prefix=f"CLM-{split.upper()}")
        write_split(cases, split_dir(split), seed=seed)
        print(f"{split}: {len(cases)} cases written (seed {seed})", file=sys.stderr)


async def run(split: str, *, llm: bool, dense: bool, fault: Fault, write: bool) -> EvalReport:
    # Simulated outages are expected here: keep their stack traces out of the console.
    logging.getLogger("vericlaim.orchestrator.pipeline").setLevel(
        logging.CRITICAL if fault != "none" else logging.WARNING
    )
    settings = Settings(llm_enabled=llm, rag_use_dense=dense)  # type: ignore[call-arg]
    pipeline = build_pipeline(settings, fault)
    folder = split_dir(split)
    outcomes = await evaluate(folder, pipeline, fault)
    report = make_report(
        outcomes, split=split, dataset_dir=folder, settings=settings, pipeline=pipeline, fault=fault
    )
    m = report.metrics
    print(
        f"{report_stem(report)}: {m.cases} cases | decision {m.decision_accuracy:.1%} | "
        f"route {m.routing_accuracy:.1%} | exact {m.exact_match:.1%} | "
        f"fraud F1 {m.fraud.f1 if m.fraud.f1 is not None else float('nan'):.2f} | "
        f"unsafe payments {m.unsafe_payments} | p95 {m.latency_ms.p95:.0f} ms",
        file=sys.stderr,
    )
    if write:
        RESULTS_DIR.mkdir(exist_ok=True)
        stem = report_stem(report)
        (RESULTS_DIR / f"{stem}.json").write_text(
            report.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        (RESULTS_DIR / f"{stem}.md").write_text(render_markdown(report), encoding="utf-8")
    return report


def adversarial(write: bool) -> int:
    """Run the adversarial tests; returns the number of failed checks."""
    from vericlaim.evaluation import adversarial as adv

    logging.getLogger("vericlaim.orchestrator.pipeline").setLevel(logging.CRITICAL)
    logging.getLogger("vericlaim.llm.client").setLevel(logging.CRITICAL)
    report = asyncio.run(adv.run_adversarial(regenerate=write))
    for s in report.summaries:
        print(f"{s.family:14} {s.mode:16} {s.passed}/{s.cases} passed, "
              f"{s.unsafe_payments} unsafe payments", file=sys.stderr)  # fmt: skip
    if write:
        RESULTS_DIR.mkdir(exist_ok=True)
        (RESULTS_DIR / "adversarial-tests.json").write_text(
            report.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        (RESULTS_DIR / "adversarial-tests.md").write_text(
            adv.render_markdown(report), encoding="utf-8"
        )
    return sum(not r.passed for r in report.results)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m vericlaim.evaluation")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="write the generated splits")
    gen.add_argument("--split", choices=[*SPLITS, "all"], default="all")

    run_p = sub.add_parser("run", help="evaluate one split")
    run_p.add_argument("--split", choices=["reference", *SPLITS], default="hidden")
    run_p.add_argument("--llm", action="store_true", help="use the configured LLM (costs money)")
    run_p.add_argument("--dense", action="store_true", help="use the dense retriever if installed")
    run_p.add_argument("--fault", choices=FAULTS, default="none")
    run_p.add_argument("--no-write", action="store_true", help="print only, write no report")

    all_p = sub.add_parser("all", help="every split without fault, then every fault on hidden")
    all_p.add_argument("--llm", action="store_true")
    all_p.add_argument("--dense", action="store_true")

    adv_p = sub.add_parser("adversarial", help="injection, out-of-domain and fairness tests")
    adv_p.add_argument("--no-write", action="store_true", help="print only, write nothing")

    args = parser.parse_args(argv)
    if args.command == "generate":
        generate(list(SPLITS) if args.split == "all" else [args.split])
    elif args.command == "adversarial":
        return 1 if adversarial(write=not args.no_write) else 0
    elif args.command == "run":
        asyncio.run(
            run(args.split, llm=args.llm, dense=args.dense, fault=args.fault,
                write=not args.no_write)
        )  # fmt: skip
    else:
        for split in ("reference", *SPLITS):
            asyncio.run(run(split, llm=args.llm, dense=args.dense, fault="none", write=True))
        for fault in FAULTS[1:]:
            asyncio.run(run("hidden", llm=args.llm, dense=args.dense, fault=fault, write=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
