"""Minimal HTTP surface for local demonstrations.

The API is a thin wrapper over the pipeline. It accepts either a local claim
folder path or a multipart upload (one claim, or a ZIP batch), stores the run
and exposes the stored decision. Authentication and long-term retention are out
of scope for the prototype.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel

from vericlaim.intake import (
    MAX_FILE_BYTES,
    MAX_TOTAL_BYTES,
    IntakeError,
    materialize_files,
    materialize_zip,
)
from vericlaim.pipeline import Pipeline
from vericlaim.persistence import RunStore


class ClaimRequest(BaseModel):
    """A claim folder submitted by path."""

    path: str


def _read_upload(file: UploadFile, limit: int = MAX_FILE_BYTES) -> bytes:
    """Read a spooled upload while enforcing a hard size limit."""
    file.file.seek(0)
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"{file.filename or 'file'} exceeds the upload limit",
        )
    return data


def create_app(pipeline: Pipeline) -> FastAPI:
    """Build the application around a configured pipeline."""
    app = FastAPI(title="VeriClaim", version="0.2.0")
    runs_path = Path(pipeline.settings.var_dir) / "vericlaim.db"

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/claims")
    def process_claim(request: ClaimRequest) -> dict:
        claim_path = Path(request.path)
        if not claim_path.is_dir():
            raise HTTPException(
                status_code=404,
                detail=f"claim folder not found: {claim_path}",
            )
        result = pipeline.run_sync(claim_path)
        return {
            "run_id": result.run_id,
            "decision": result.decision.model_dump(mode="json"),
        }

    @app.post("/claims/upload")
    def upload_claim(files: list[UploadFile] = File(...)) -> dict:
        """Process one claim (flat files) or a batch (one ZIP of folders)."""
        if not files:
            raise HTTPException(status_code=400, detail="no files uploaded")
        with tempfile.TemporaryDirectory(prefix="vericlaim-upload-") as tmp:
            root = Path(tmp)
            try:
                if len(files) == 1 and (files[0].filename or "").lower().endswith(
                    ".zip"
                ):
                    data = _read_upload(files[0], limit=MAX_TOTAL_BYTES)
                    claims = materialize_zip(data, root)
                else:
                    if any(
                        (file.filename or "").lower().endswith(".zip")
                        for file in files
                    ):
                        raise IntakeError(
                            "upload a ZIP alone, or upload the files of one claim"
                        )
                    pairs = []
                    for file in files:
                        data = _read_upload(file)
                        pairs.append((file.filename or "upload.bin", data))
                    claims = materialize_files(pairs, root)
            except IntakeError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            results = [pipeline.run_sync(claim) for claim in claims]

        if len(results) == 1:
            result = results[0]
            return {
                "run_id": result.run_id,
                "decision": result.decision.model_dump(mode="json"),
            }
        return {
            "count": len(results),
            "claims": [
                {
                    "run_id": result.run_id,
                    "decision": result.decision.model_dump(mode="json"),
                }
                for result in results
            ],
        }

    @app.get("/claims/{run_id}")
    def read_decision(run_id: str) -> dict:
        with RunStore(runs_path) as run_store:
            payload = run_store.get(run_id)
        if payload is None:
            raise HTTPException(status_code=404, detail="run not found")
        return payload

    return app
