"""Backward-compatible entry point for the integrated VeriClaim API.

``backend.api.main.create_app`` now owns both the core and multimodal routers.
Keeping this module avoids breaking existing launch commands without registering
the multimodal routes a second time.

    .venv\\Scripts\\python -m uvicorn backend.multimodal.integrated_app:app --port 8000

Requires the core dependencies (pyproject.toml) and a reachable MongoDB
(``docker compose up -d mongodb``).
"""

from __future__ import annotations

from backend.api.main import create_app

app = create_app()
