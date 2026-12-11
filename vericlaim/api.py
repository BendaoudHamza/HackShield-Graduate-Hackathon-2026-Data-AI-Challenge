"""S9 (optional) - FastAPI wrapper: ``GET /health`` and ``POST /claims/analyze``.

    uvicorn vericlaim.api:app --reload          (serves the repo's ``data/`` folder)

``POST /claims/analyze`` body: ``{"claims_path": "synthetic-dataset/claims.json", "claim_id": "CLM-SYN-001"}``.
``claims_path`` is relative to the data folder (a leading ``data/`` is accepted). Every path is resolved
(symlinks and ``..`` included) and must stay inside the data folder:

    403  the path resolves outside the data folder (or is absolute)
    404  the file does not exist, or is not a ``.json`` file
    400  the path is malformed (NUL byte), or is a file the data folder holds but that is not a claims file
         (a directory, or a non-JSON extension that exists, e.g. the contract ``.md``)

An unknown ``claim_id`` is not an HTTP error: the pipeline returns a human-review result, like the CLI.
The pipeline itself never raises; the response is ``cli.result_summary`` (decision, risk level, letter,
errors, arbiter source, warnings, timings). Requires ``pip install fastapi uvicorn``.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from vericlaim.cli import DEFAULT_DATA_DIR, result_summary
from vericlaim.orchestrator import CONTRACT_FILE_NAME, Pipeline

__all__ = ["AnalyzeRequest", "app", "create_app", "resolve_inside"]


class AnalyzeRequest(BaseModel):
    claims_path: str = Field(min_length=1, max_length=500, description="claims JSON file, relative to the data folder")
    claim_id: str | None = Field(default=None, max_length=200, description="claim to run (optional for one-claim files)")


def resolve_inside(data_dir: Path, requested: str) -> Path:
    """Resolve ``requested`` against ``data_dir``; refuse anything that is not a claims JSON file inside it."""
    if "\x00" in requested:
        raise HTTPException(status_code=400, detail="invalid path")

    root = data_dir.resolve()
    raw = Path(requested)
    if raw.is_absolute():
        raise HTTPException(status_code=403, detail="path outside the data folder")

    # "data/synthetic-dataset/claims.json" is accepted as well as "synthetic-dataset/claims.json".
    candidate = root / raw
    if raw.parts and raw.parts[0] == root.name and not candidate.exists():
        candidate = root.parent / raw
    try:
        resolved = candidate.resolve()
        resolved.relative_to(root)
    except (ValueError, OSError, RuntimeError):
        raise HTTPException(status_code=403, detail="path outside the data folder") from None

    if not resolved.exists():
        raise HTTPException(status_code=404, detail="claims file not found")
    if not resolved.is_file():
        raise HTTPException(status_code=400, detail="not a file")
    if resolved.suffix.lower() != ".json":
        raise HTTPException(status_code=400, detail="only .json claims files are accepted")
    return resolved


def create_app(data_dir: Path | str = DEFAULT_DATA_DIR) -> FastAPI:
    data = Path(data_dir)
    contract = data / "synthetic-dataset" / "contracts" / CONTRACT_FILE_NAME
    pipeline = Pipeline(contract_path=contract if contract.is_file() else None)

    api = FastAPI(title="vericlaim", description="Explainable claim triage (draft decisions for a human).")

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # A plain ``def`` runs in FastAPI's threadpool, so the blocking pipeline does not stall the event loop.
    @api.post("/claims/analyze")
    def analyze(request: AnalyzeRequest) -> dict:
        path = resolve_inside(data, request.claims_path)
        return result_summary(pipeline.run(path, request.claim_id))

    return api


app = create_app()