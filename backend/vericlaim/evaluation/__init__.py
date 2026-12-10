"""Evaluation: labelled perturbation generator, runner with fault injection, metrics, reports."""

from vericlaim.evaluation.generator import (
    BUILDERS,
    DEFAULT_MIX,
    CaseLabel,
    GeneratedCase,
    generate_cases,
    write_split,
)
from vericlaim.evaluation.metrics import CaseOutcome, EvalMetrics, compute_metrics, percentile
from vericlaim.evaluation.report import render_markdown
from vericlaim.evaluation.runner import (
    FAULTS,
    EvalReport,
    build_pipeline,
    evaluate,
    load_labels,
    make_report,
    outcome_of,
)

__all__ = [
    "BUILDERS",
    "DEFAULT_MIX",
    "FAULTS",
    "CaseLabel",
    "CaseOutcome",
    "EvalMetrics",
    "EvalReport",
    "GeneratedCase",
    "build_pipeline",
    "compute_metrics",
    "evaluate",
    "generate_cases",
    "load_labels",
    "make_report",
    "outcome_of",
    "percentile",
    "render_markdown",
    "write_split",
]
