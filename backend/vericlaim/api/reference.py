"""Read-only reference data for the frontend: known policies and evaluation reports.

Both come from versioned files (``data/synthetic-dataset/policies.json`` and
``results/eval-*.json``); nothing here runs the pipeline.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from vericlaim.api.services import Services, get_services
from vericlaim.config import REPO_ROOT

router = APIRouter()

Services_ = Annotated[Services, Depends(get_services)]

#: Folder of the evaluation reports (versioned results).
RESULTS_DIR = REPO_ROOT / "results"
_REPORT_NAME = re.compile(r"^eval-[a-z0-9_-]+$")


class PolicyInfo(BaseModel):
    """A synthetic policy that a new claim can reference."""

    policy_id: str
    product: str | None = None
    coverage: list[str]
    deductible_eur: float
    effective_from: str | None = None
    effective_to: str | None = None


class ReportInfo(BaseModel):
    """Index entry of one evaluation report."""

    name: str
    split: str
    mode: str
    fault: str
    blind: bool
    cases: int
    decision_accuracy: float
    routing_accuracy: float
    exact_match: float
    unsafe_payments: int


@router.get("/policies", response_model=list[PolicyInfo], tags=["reference"])
def list_policies(services: Services_) -> list[PolicyInfo]:
    """Policies of the synthetic dataset (synthetic data, no personal information)."""
    path = services.settings.data_dir / "synthetic-dataset" / "policies.json"
    if not path.is_file():
        return []
    return [PolicyInfo.model_validate(p) for p in json.loads(path.read_text(encoding="utf-8"))]


def _report_files() -> dict[str, tuple[Any, bool]]:
    """``name -> (path, blind)``; the frozen blind reports are prefixed with ``blind-``."""
    files: dict[str, tuple[Any, bool]] = {}
    for path in sorted(RESULTS_DIR.glob("eval-*.json")):
        files[path.stem] = (path, False)
    for path in sorted((RESULTS_DIR / "blind").glob("eval-*.json")):
        files[f"blind-{path.stem}"] = (path, True)
    return files


@router.get("/evaluation/reports", response_model=list[ReportInfo], tags=["evaluation"])
def list_reports() -> list[ReportInfo]:
    """Every evaluation report in ``results/`` (latest runs and the frozen blind run)."""
    infos: list[ReportInfo] = []
    for name, (path, blind) in _report_files().items():
        data = json.loads(path.read_text(encoding="utf-8"))
        cfg, m = data["config"], data["metrics"]
        infos.append(
            ReportInfo(
                name=name,
                split=cfg["split"],
                mode=cfg["mode"],
                fault=cfg["fault"],
                blind=blind,
                cases=m["cases"],
                decision_accuracy=m["decision_accuracy"],
                routing_accuracy=m["routing_accuracy"],
                exact_match=m["exact_match"],
                unsafe_payments=m["unsafe_payments"],
            )
        )
    return infos


@router.get("/evaluation/reports/{name}", tags=["evaluation"])
def get_report(name: str) -> dict[str, Any]:
    """Full report: config, metrics and every case outcome."""
    stem = name.removeprefix("blind-")
    if not _REPORT_NAME.match(stem):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown report")
    entry = _report_files().get(name)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown report")
    data: dict[str, Any] = json.loads(entry[0].read_text(encoding="utf-8"))
    return data
