"""Local dev server for the multimodal part ONLY (until Douaa's API is merged).

    .venv\\Scripts\\python -m uvicorn backend.multimodal.devserver:app --port 8000

It serves /api/v1/multimodal/* and a health route. Claim, evidence, decision and
review routes do not exist here: the frontend then shows them as unavailable.
It is not a replacement for backend/api/main.py and holds no EvidenceStore.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from backend.multimodal.router import router

SERVICE_HEADER = {"x-vericlaim-service": "multimodal-dev"}

app = FastAPI(title="DeepVision multimodal dev server", version="0.1.0")
app.include_router(router)


@app.get("/api/v1/multimodal/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "multimodal-dev"}


@app.api_route("/api/v1/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def decision_api_absent(path: str) -> JSONResponse:
    """Any other /api/v1 route belongs to the decision API (Douaa), absent here.

    Answer 503 + a service header instead of a bare 404, so the frontend can say
    "decision API not started" rather than "claim not found". Nothing is stored.
    """
    return JSONResponse(
        status_code=503,
        headers=SERVICE_HEADER,
        content={"detail": f"API de décision non démarrée : ce serveur ne fournit que /api/v1/multimodal (route demandée : /api/v1/{path})."},
    )
