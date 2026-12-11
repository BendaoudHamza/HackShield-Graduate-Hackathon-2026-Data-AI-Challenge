"""Local API endpoints for running and inspecting claim datasets."""

import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data"
OUTPUT_ROOT = DATA_ROOT / "output"
ALLOWED_DATASETS = ("synthetic-dataset", "custom-test")
RUN_LOCK = Lock()

app = FastAPI(
    title="VeriClaim API",
    description="Run synthetic claim pipelines and inspect their outputs.",
    version="0.1.0",
)


class RunRequest(BaseModel):
    """Select one of the repository's prepared datasets to process."""

    dataset: Literal["synthetic-dataset", "custom-test"] = "synthetic-dataset"


def read_json_array(path: Path) -> list[dict]:
    """Read a JSON object or array as a list of records."""
    if not path.exists():
        return []
    value = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(value, dict):
        return [value]
    if not isinstance(value, list):
        raise HTTPException(500, f"{path.name} must contain a JSON object or array.")
    return value


def read_outputs(dataset: str) -> dict[str, list[dict]]:
    """Return output records belonging to the selected dataset."""
    claims_path = DATA_ROOT / dataset / "claims.json"
    if not claims_path.is_file():
        raise HTTPException(404, f"Dataset {dataset!r} is unavailable.")

    claim_rows = json.loads(claims_path.read_text(encoding="utf-8"))
    claim_ids = {
        row["claim_id"]
        for row in claim_rows
        if isinstance(row, dict) and isinstance(row.get("claim_id"), str)
    }
    errors = [
        row
        for row in read_json_array(OUTPUT_ROOT / "errors.json")
        if row.get("claim_id") in claim_ids
    ]
    failed_ids = {row.get("claim_id") for row in errors}
    return {
        "evidence_stores": [
            row
            for row in read_json_array(OUTPUT_ROOT / "evidence-store.json")
            if row.get("claim_id") in claim_ids
            and row.get("claim_id") not in failed_ids
        ],
        "decisions": [
            row
            for row in read_json_array(OUTPUT_ROOT / "decision.json")
            if row.get("claim_id") in claim_ids
            and row.get("claim_id") not in failed_ids
        ],
        "errors": errors,
    }


@app.get("/health", tags=["status"])
def health() -> dict[str, str]:
    """Check whether the local API is running."""
    return {"status": "ok"}


@app.get("/datasets", tags=["datasets"])
def list_datasets() -> list[dict[str, object]]:
    """List the prepared datasets and their claim identifiers."""
    datasets = []
    for name in ALLOWED_DATASETS:
        claims_path = DATA_ROOT / name / "claims.json"
        policies_path = DATA_ROOT / name / "policies.json"
        if not claims_path.is_file() or not policies_path.is_file():
            continue
        claims = json.loads(claims_path.read_text(encoding="utf-8"))
        datasets.append(
            {
                "dataset": name,
                "claim_ids": [
                    row.get("claim_id")
                    for row in claims
                    if isinstance(row, dict) and row.get("claim_id")
                ],
            }
        )
    return datasets


@app.post("/runs", tags=["runs"])
def run_dataset(request: RunRequest) -> dict[str, object]:
    """Run all claims in a prepared dataset and return logs and outputs."""
    dataset_path = DATA_ROOT / request.dataset
    if not (dataset_path / "claims.json").is_file():
        raise HTTPException(404, f"Dataset {request.dataset!r} is unavailable.")
    if not RUN_LOCK.acquire(blocking=False):
        raise HTTPException(409, "A claim run is already in progress.")

    try:
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "src.orchestrator",
                    "--dataset-path",
                    str(dataset_path),
                ],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                timeout=900,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise HTTPException(
                504, "Claim run exceeded the 15-minute limit."
            ) from error

        outputs = read_outputs(request.dataset)
        if result.returncode != 0:
            run_status = "failed"
        elif outputs["errors"]:
            run_status = "completed_with_errors"
        else:
            run_status = "completed"
        return {
            "dataset": request.dataset,
            "status": run_status,
            "exit_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            **outputs,
        }
    finally:
        RUN_LOCK.release()


@app.get("/results", tags=["results"])
def get_results(
    dataset: Literal["synthetic-dataset", "custom-test"] = Query(
        default="synthetic-dataset"
    ),
) -> dict[str, list[dict]]:
    """Read the latest EvidenceStores, decisions, and errors for a dataset."""
    return read_outputs(dataset)
