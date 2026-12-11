"""Held-out benchmark: 40 labelled claims generated from the shipped pack.

Eight scenario families are repeated five times. Labels are defined by construction
from the policy clauses, not by running the pipeline; they are still written by the
team, so the benchmark demonstrates behaviour, not generalisation.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from vericlaim.contracts.claim import Attachment, AttachmentKind, AttachmentRef, ClaimFolder
from vericlaim.evaluation.harness import (
    CaseOutcome,
    _clone,
    _with_declared_amount,
    _with_description,
    _with_incident_date,
    _with_incident_type,
    _with_scanned_estimate,
    _without_estimate,
    load_synthetic_cases,
    run_case,
)

SCENARIOS: dict[str, tuple[str, str, str]] = {
    "covered": ("covered", "automatic", "low"),
    "missing_estimate": ("undetermined", "human_review", "unknown"),
    "amount_tampered": ("undetermined", "fraud_review", "high"),
    "date_outside_window": ("not_covered", "automatic", "low"),
    "mechanical_failure": ("not_covered", "automatic", "low"),
    "estimate_before_incident": ("undetermined", "fraud_review", "unknown"),
    "missing_damage_photo": ("undetermined", "human_review", "unknown"),
    "scanned_estimate": ("covered", "automatic", "low"),
}


class BenchmarkCase(BaseModel):
    """One generated claim with its expected outcome."""

    model_config = ConfigDict(extra="forbid")

    name: str
    folder: ClaimFolder
    expected_decision: str
    expected_route: str
    expected_fraud_risk: str


def _without_images(folder: ClaimFolder) -> ClaimFolder:
    clone = _clone(folder)
    clone.attachments = [
        attachment
        for attachment in clone.attachments
        if attachment.kind is not AttachmentKind.IMAGE
    ]
    clone.form.attachments = [
        ref
        for ref in clone.form.attachments
        if not ref.path.lower().endswith((".svg", ".png", ".jpg", ".jpeg", ".webp"))
    ]
    return clone


def _with_early_estimate(folder: ClaimFolder, work_dir: Path) -> ClaimFolder:
    from decimal import Decimal

    early = work_dir / "early-estimate.txt"
    early.write_text(
        "DEVIS DE REPARATION\n"
        "Reference: DEV-EARLY\n"
        "Montant total TTC: 1850 EUR\n"
        "Date du devis: 2026-11-01\n",
        encoding="utf-8",
    )
    clone = _clone(folder)
    clone.attachments = [
        attachment
        for attachment in clone.attachments
        if "repair-estimate" not in attachment.relative_path
    ]
    clone.attachments.append(
        Attachment(
            path=early,
            relative_path=early.name,
            kind=AttachmentKind.DOCUMENT,
            exists=True,
            size_bytes=early.stat().st_size,
        )
    )
    clone.form.attachments = [
        ref for ref in clone.form.attachments if "repair-estimate" not in ref.path
    ]
    clone.form.attachments.append(
        AttachmentRef(type="document", path=early.name)
    )
    if clone.form.estimated_amount_eur is None:
        clone.form.estimated_amount_eur = Decimal(1850)
    return clone


def _scenario_folder(
    name: str,
    base: ClaimFolder,
    work_dir: Path,
) -> ClaimFolder:
    if name == "covered":
        return _clone(base)
    if name == "missing_estimate":
        return _without_estimate(base)
    if name == "amount_tampered":
        return _with_declared_amount(base, 9800)
    if name == "date_outside_window":
        return _with_incident_date(base, "2027-02-15")
    if name == "mechanical_failure":
        return _with_incident_type(base, "mechanical_failure")
    if name == "estimate_before_incident":
        return _with_early_estimate(base, work_dir)
    if name == "missing_damage_photo":
        return _without_images(base)
    if name == "scanned_estimate":
        return _with_scanned_estimate(base, work_dir)
    raise ValueError(f"unknown scenario: {name}")


def build_benchmark(
    synthetic_dir: Path,
    work_dir: Path,
    repeats: int = 5,
) -> list[BenchmarkCase]:
    """Build the labelled benchmark (default 8 scenarios × 5 = 40 claims)."""
    base = load_synthetic_cases(synthetic_dir)[0]
    cases: list[BenchmarkCase] = []
    for name, (decision, route, fraud) in SCENARIOS.items():
        for index in range(repeats):
            cases.append(
                BenchmarkCase(
                    name=f"{name}-{index + 1}",
                    folder=_scenario_folder(name, base, work_dir),
                    expected_decision=decision,
                    expected_route=route,
                    expected_fraud_risk=fraud,
                )
            )
    return cases


def run_benchmark(pipeline, cases: list[BenchmarkCase]) -> list[CaseOutcome]:
    """Execute every case once and compare with its expected outcome."""
    return [
        run_case(
            pipeline,
            case.folder,
            {
                "coverage_decision": case.expected_decision,
                "route": case.expected_route,
                "fraud_risk": case.expected_fraud_risk,
            },
        )
        for case in cases
    ]
