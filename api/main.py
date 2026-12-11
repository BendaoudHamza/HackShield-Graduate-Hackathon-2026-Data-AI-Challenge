"""Local API and dashboard for processing one claim at a time."""

import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data"
OUTPUT_ROOT = DATA_ROOT / "output"
STATIC_ROOT = Path(__file__).resolve().parent / "static"
ALLOWED_DATASETS = ("synthetic-dataset", "custom-test")
RUN_LOCK = Lock()

app = FastAPI(
    title="VeriClaim API",
    description="Select and process synthetic claims one at a time.",
    version="0.1.0",
)


class RunRequest(BaseModel):
    """Choose one prepared dataset and one claim to process."""

    dataset: Literal["synthetic-dataset", "custom-test"]
    claim_id: str


def dataset_claims(dataset: str) -> list[dict]:
    """Load the claim records from an allowlisted dataset."""
    claims_path = DATA_ROOT / dataset / "claims.json"
    if not claims_path.is_file():
        raise HTTPException(404, f"Dataset {dataset!r} is unavailable.")
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    if not isinstance(claims, list):
        raise HTTPException(500, "claims.json must contain a JSON array.")
    return claims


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


def hide_project_path(value: str | None) -> str | None:
    """Keep project-relative paths while removing machine-specific parents."""
    if value is None:
        return None
    root = str(PROJECT_ROOT.resolve())
    return (
        value.replace(f"{root}/", f"{PROJECT_ROOT.name}/")
        .replace(f"{root}\\", f"{PROJECT_ROOT.name}/")
        .replace(root, PROJECT_ROOT.name)
    )


def read_outputs(
    dataset: str, claim_id: str | None = None
) -> dict[str, list[dict]]:
    """Return output records for a dataset or a selected claim."""
    claim_ids = {
        row["claim_id"]
        for row in dataset_claims(dataset)
        if isinstance(row, dict) and isinstance(row.get("claim_id"), str)
    }
    if claim_id is not None:
        if claim_id not in claim_ids:
            raise HTTPException(404, f"Claim {claim_id!r} is unavailable.")
        claim_ids = {claim_id}

    output_dir = OUTPUT_ROOT / dataset
    stored_errors = [
        row
        for row in read_json_array(output_dir / "errors.json")
        if row.get("claim_id") in claim_ids
    ]
    errors = [
        {
            **record,
            "errors": [
                {
                    **error,
                    "message": hide_project_path(error.get("message", "")),
                    "source_ref": hide_project_path(error.get("source_ref", "")),
                }
                for error in record.get("errors", [])
            ],
        }
        for record in stored_errors
    ]
    failed_ids = {row.get("claim_id") for row in errors}
    return {
        "evidence_stores": [
            row
            for row in read_json_array(output_dir / "evidence-store.json")
            if row.get("claim_id") in claim_ids
            and row.get("claim_id") not in failed_ids
        ],
        "decisions": [
            row
            for row in read_json_array(output_dir / "decision.json")
            if row.get("claim_id") in claim_ids
            and row.get("claim_id") not in failed_ids
        ],
        "errors": errors,
    }


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    """Serve the local claim-selection dashboard."""
    return FileResponse(STATIC_ROOT / "index.html")


@app.get("/health", tags=["status"])
def health() -> dict[str, str]:
    """Check whether the local API is running."""
    return {"status": "ok"}


@app.get("/datasets", tags=["datasets"])
def list_datasets() -> list[dict[str, object]]:
    """List prepared datasets with their claim IDs."""
    datasets = []
    for name in ALLOWED_DATASETS:
        claims_path = DATA_ROOT / name / "claims.json"
        policies_path = DATA_ROOT / name / "policies.json"
        if not claims_path.is_file() or not policies_path.is_file():
            continue
        claims = dataset_claims(name)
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


@app.get("/datasets/{dataset}/claims/{claim_id}", tags=["datasets"])
def get_claim(
    dataset: Literal["synthetic-dataset", "custom-test"], claim_id: str
) -> dict:
    """Return the selected synthetic claim manifest without attachment bytes."""
    claim = next(
        (
            row
            for row in dataset_claims(dataset)
            if isinstance(row, dict) and row.get("claim_id") == claim_id
        ),
        None,
    )
    if claim is None:
        raise HTTPException(404, f"Claim {claim_id!r} is unavailable.")
    return claim


@app.post("/runs", tags=["runs"])
def run_claim(request: RunRequest) -> dict[str, object]:
    """Process one selected claim and return its status and output records."""
    if not any(
        isinstance(row, dict) and row.get("claim_id") == request.claim_id
        for row in dataset_claims(request.dataset)
    ):
        raise HTTPException(404, f"Claim {request.claim_id!r} is unavailable.")
    if not RUN_LOCK.acquire(blocking=False):
        raise HTTPException(409, "A claim is already being processed.")

    output_dir = OUTPUT_ROOT / request.dataset
    try:
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "src.orchestrator",
                    "--dataset-path",
                    str(DATA_ROOT / request.dataset),
                    "--output-dir",
                    str(output_dir),
                    "--claim-id",
                    request.claim_id,
                ],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                timeout=900,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise HTTPException(
                504, "Claim processing exceeded the 15-minute limit."
            ) from error

        outputs = read_outputs(request.dataset, request.claim_id)
        if result.returncode != 0:
            status = "failed"
        elif outputs["errors"]:
            status = "completed_with_errors"
        else:
            status = "completed"
        return {
            "dataset": request.dataset,
            "claim_id": request.claim_id,
            "status": status,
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
    claim_id: str | None = None,
) -> dict[str, list[dict]]:
    """Read saved results for all claims or one selected claim."""
    return read_outputs(dataset, claim_id)


app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")
