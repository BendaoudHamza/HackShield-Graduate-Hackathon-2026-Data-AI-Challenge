"""VeriClaim API entry point.

Run locally:  uv run uvicorn main:app --reload      (from backend/)
In Docker:    docker compose up -d --build           (the backend image starts uvicorn)

The claim endpoints come next; the API stays a thin shell around
`run_claim` and holds no decision logic.
"""

from fastapi import FastAPI

app = FastAPI(title="VeriClaim API", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: status and version."""
    return {"status": "ok", "service": "vericlaim-backend", "version": app.version}
