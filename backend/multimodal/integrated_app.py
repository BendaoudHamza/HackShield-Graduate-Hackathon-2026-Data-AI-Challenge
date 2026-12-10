"""Local integration entry point: the core VeriClaim API plus the multimodal routes.

The core application is built by ``backend.api.main.create_app`` exactly as the
core team ships it; this module only adds the additive ``/api/v1/multimodal``
router. It changes no core route and no core module.

    .venv\\Scripts\\python -m uvicorn backend.multimodal.integrated_app:app --port 8000

Requires the core dependencies (pyproject.toml) and a reachable MongoDB
(``docker compose up -d mongodb``).
"""

from __future__ import annotations

from backend.api.main import create_app
from backend.multimodal.router import router as multimodal_router

app = create_app()
app.include_router(multimodal_router)
