"""Local dev server for the multimodal part ONLY (until Douaa's API is merged).

    .venv\\Scripts\\python -m uvicorn backend.multimodal.devserver:app --port 8000

It serves /api/v1/multimodal/* and a health route. Claim, evidence, decision and
review routes do not exist here: the frontend then shows them as unavailable.
It is not a replacement for backend/api/main.py and holds no EvidenceStore.
"""

from __future__ import annotations

from fastapi import FastAPI

from backend.multimodal.router import router

app = FastAPI(title="DeepVision multimodal dev server", version="0.1.0")
app.include_router(router)


@app.get("/api/v1/multimodal/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "multimodal-dev"}
