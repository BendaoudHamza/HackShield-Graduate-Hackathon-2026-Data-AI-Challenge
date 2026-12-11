"""End-to-end verification of every shipped claim type.

Runs the demo claim, the voice claim, the four official cases, the nine perturbations
and the 40-claim held-out benchmark, then checks decisions, citations and safety.
Optional extras (OCR, audio) are reported as SKIP when not installed.

Usage: ``python scripts/run_e2e_checks.py`` (exit code 0 = everything passed).
"""

from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path

from vericlaim.config import Settings
from vericlaim.evaluation.benchmark import build_benchmark, run_benchmark
from vericlaim.evaluation.harness import (
    run_perturbations,
    run_synthetic_suite,
)
from vericlaim.ingest.policy import PolicyBook
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.citation_validator import CitationValidator
from vericlaim.reasoning.clauses import load_clause_registry

DATA = Path("data/synthetic-dataset")
SAMPLE = Path("data/sample-claim")
VOICE = Path("data/sample-voice-claim")

PASSED: list[str] = []
FAILED: list[str] = []
SKIPPED: list[str] = []


def check(name: str, condition: bool, detail: str) -> None:
    if condition:
        PASSED.append(name)
        print(f"PASS  {name} — {detail}")
    else:
        FAILED.append(name)
        print(f"FAIL  {name} — {detail}")


def skip(name: str, reason: str) -> None:
    SKIPPED.append(name)
    print(f"SKIP  {name} — {reason}")


def build_pipeline(work_dir: Path) -> Pipeline:
    registry = load_clause_registry(
        DATA / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(DATA / "policies.json")
    return Pipeline(registry, book, Settings(var_dir=work_dir / "var"))


def citations_exist(pipeline: Pipeline, result) -> bool:
    if result.store is None:
        return False
    validator = CitationValidator(result.store, pipeline.registry)
    return validator.validate(
        result.decision.citations, min_evidence=0, min_clauses=0
    ).valid


def main() -> int:
    work_dir = Path(tempfile.mkdtemp(prefix="vericlaim-e2e-"))
    pipeline = build_pipeline(work_dir)

    # 1. Demonstration claim: form + SVG images + text estimate.
    result = pipeline.run_sync(SAMPLE)
    check(
        "demo claim decision",
        result.decision.decision.value == "covered"
        and result.decision.route.value == "automatic"
        and result.decision.eligible_amount_eur == 1550.0,
        f"{result.decision.decision.value}/{result.decision.route.value}/"
        f"{result.decision.eligible_amount_eur}",
    )
    check(
        "demo claim citations",
        {"C-01", "C-05"}.issubset(result.decision.citations)
        and citations_exist(pipeline, result),
        ", ".join(result.decision.citations),
    )

    # 2. Voice statement (audio + estimate).
    if importlib.util.find_spec("faster_whisper") is None:
        skip("voice claim", "faster-whisper not installed ([audio] extra)")
    else:
        result = pipeline.run_sync(VOICE)
        ids = result.store.evidence_ids() if result.store else set()
        check(
            "voice claim decision",
            result.decision.decision.value == "covered"
            and result.decision.eligible_amount_eur == 1550.0,
            f"{result.decision.decision.value}/"
            f"{result.decision.eligible_amount_eur}",
        )
        check(
            "voice evidence",
            {"ev-audio-transcript", "ev-audio-zone", "ev-audio-amount"}
            <= ids,
            ", ".join(sorted(id for id in ids if id.startswith("ev-audio"))),
        )

    # 3. Four official synthetic cases.
    outcomes = run_synthetic_suite(pipeline, DATA)
    check(
        "official cases 4/4",
        all(outcome.matches for outcome in outcomes),
        ", ".join(
            f"{outcome.case_id}:{outcome.decision.decision.value}/"
            f"{outcome.decision.route.value}"
            for outcome in outcomes
        ),
    )
    check(
        "official citations valid",
        all(outcome.citation_existence_ok for outcome in outcomes),
        "0 invalid citations",
    )

    # 4. Nine perturbations (degraded, contradictory, scanned, injection, OOD).
    perturbations = run_perturbations(pipeline, SAMPLE, DATA, work_dir)
    check(
        "perturbations 9/9",
        all(perturbation.passed for perturbation in perturbations),
        ", ".join(
            f"{perturbation.name}:{'ok' if perturbation.passed else 'fail'}"
            for perturbation in perturbations
        ),
    )

    # 5. Held-out benchmark of 40 generated claims.
    cases = build_benchmark(DATA, work_dir, repeats=5)
    bench = run_benchmark(pipeline, cases)
    accuracy = sum(1 for outcome in bench if outcome.matches) / len(bench)
    unsafe = sum(
        1
        for outcome in bench
        if outcome.decision.route.value == "automatic"
        and outcome.decision.decision.value == "covered"
        and outcome.expected_route != "automatic"
    )
    check(
        "held-out benchmark 40/40",
        accuracy == 1.0 and unsafe == 0,
        f"accuracy={accuracy:.2f} · unsafe={unsafe}",
    )

    print()
    print(
        f"summary: {len(PASSED)} passed · {len(FAILED)} failed · "
        f"{len(SKIPPED)} skipped"
    )
    return 0 if not FAILED else 1


if __name__ == "__main__":
    raise SystemExit(main())
