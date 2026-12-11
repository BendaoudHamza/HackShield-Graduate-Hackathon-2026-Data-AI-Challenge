"""Minimal HTTP surface for local demonstrations.

The API is a thin wrapper over the pipeline: it processes a claim folder path, stores
the run and exposes the stored decision. It is intended for local use — authentication
and upload handling are out of scope for the prototype.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from vericlaim.pipeline import Pipeline
from vericlaim.persistence import RunStore


class ClaimRequest(BaseModel):
    """A claim folder submitted by path."""

    path: str


def create_app(pipeline: Pipeline) -> FastAPI:
    """Build the application around a configured pipeline."""
    app = FastAPI(title="VeriClaim", version="0.1.0")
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

    @app.get("/claims/{run_id}")
    def read_decision(run_id: str) -> dict:
        with RunStore(runs_path) as run_store:
            payload = run_store.get(run_id)
        if payload is None:
            raise HTTPException(status_code=404, detail="run not found")
        return payload

    return app
