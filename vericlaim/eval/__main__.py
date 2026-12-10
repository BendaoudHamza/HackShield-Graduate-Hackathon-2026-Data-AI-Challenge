"""Run the frozen, offline VeriClaim evaluation and optionally build the PDFs."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from scripts.build_report import build_pdfs
from vericlaim.eval import run_evaluation


def _percent(value: float | None) -> str:
    return f"{value:.1%}" if value is not None else "N/A"


def _summary(metrics: dict) -> None:
    splits = [metrics["splits"][split] for split in ("dev", "heldout")]
    print(f"{'Metric':<26} {'Development':>14} {'Frozen held-out':>16}")
    print("-" * 58)

    def row(label: str, dev: str, heldout: str) -> None:
        print(f"{label:<26} {dev:>14} {heldout:>16}")

    row("Cases", *(str(split["case_count"]) for split in splits))
    for label, key in (
        ("Decision accuracy", "decision_accuracy"),
        ("Route accuracy", "route_accuracy"),
        ("Required citations present", "citation_exact_accuracy"),
        ("Invalid citation rate", "invalid_citation_rate"),
    ):
        row(label, *(_percent(split[key]) for split in splits))
    for label, key in (("Fraud review precision", "precision"), ("Fraud review recall", "recall"),
                       ("Fraud review F1", "f1")):
        row(label, *(_percent(split["fraud_review_metrics"][key]) for split in splits))
    for key in ("p50", "p95"):
        row(f"Latency {key}", *(f"{split['latency_ms'][key]:.3f} ms" for split in splits))

    with_image = metrics["image_ablation"]["with_image"]
    without_image = metrics["image_ablation"]["without_image"]
    print("\nHeld-out image ablation (with image / without image)")
    for label, key in (("Decision accuracy", "decision_accuracy"), ("Route accuracy", "route_accuracy"),
                       ("Fraud review F1", "fraud_review_f1")):
        a, b = with_image[key], without_image[key]
        delta = f" ({(a - b) * 100:+.1f} pp)" if a is not None and b is not None else ""
        print(f"  {label:<26} {_percent(a)} / {_percent(b)}{delta}")
    counts = [f"{variant['ablation_sensitive_caught']}/{variant['ablation_sensitive_total']}"
              for variant in (with_image, without_image)]
    print(f"  {'Sensitive cases caught':<26} {counts[0]} / {counts[1]}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("results"), help="Metrics and charts directory")
    parser.add_argument("--no-charts", action="store_true", help="Write metrics only")
    parser.add_argument("--build-report", type=Path, metavar="DIR", help="Build the report and defense slides in DIR")
    args = parser.parse_args(argv)

    metrics_path = args.output_dir / "metrics.json"
    try:
        metrics = run_evaluation(output_dir=args.output_dir, generate_charts=not args.no_charts)
        pdfs = build_pdfs(metrics_path, args.build_report, charts_dir=args.output_dir) if args.build_report else ()
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    _summary(metrics)
    print(f"\nMetrics  {metrics_path}")
    for path in metrics.get("charts", {}).values():
        print(f"Chart    {args.output_dir / path}")
    for path in pdfs:
        print(f"PDF      {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
