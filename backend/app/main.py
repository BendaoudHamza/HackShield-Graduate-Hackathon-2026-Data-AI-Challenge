"""Point d'entrée FastAPI de VeriClaim.

Démarrage : uvicorn app.main:app --host 0.0.0.0 --port 8000
La documentation interactive est servie sur /docs (Swagger).
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.api.routes import auth, claims, misc
from app.config import REPO_ROOT, settings
from app.database import init_db
from app.pipeline.errors import PipelineError
from app.security import ensure_jwt_secret


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    ensure_jwt_secret()
    yield


app = FastAPI(
    title="VeriClaim — HackShield Graduate Hackathon E2",
    description=(
        "Prototype de tri et d'arbitrage de sinistres automobiles : pipeline "
        "déterministe multi-agents, EvidenceStore contractuel, score de fraude "
        "explicable et arbitre aveugle aux pièces brutes."
    ),
    version=settings.app_version,
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
if origins != ["*"]:
    app.add_middleware(CORSMiddleware, allow_origins=origins,
                       allow_credentials=True, allow_methods=["*"],
                       allow_headers=["*"])
else:
    app.add_middleware(CORSMiddleware, allow_origins=["*"],
                       allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(claims.router, prefix=settings.api_prefix)
app.include_router(misc.router, prefix=settings.api_prefix)


@app.exception_handler(PipelineError)
async def pipeline_error_handler(request: Request, exc: PipelineError):
    """Les erreurs de pipeline restent observables (état + message)."""
    return JSONResponse(
        status_code=422,
        content={
            "error": exc.state.value,
            "message": exc.message,
            "details": exc.details,
        },
    )


# ---------------------------------------------------------------- SPA (déploiement)
# En développement le frontend est servi par Vite (port 3000, proxy /api).
# Si un build de production est présent (frontend/dist), FastAPI le sert
# directement : même origine, fallback SPA pour les routes du react-router.
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


@app.get("/")
def root():
    index = FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "api": settings.api_prefix,
    }


if FRONTEND_DIST.is_dir():
    _dist = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        """Fichiers statiques du build, sinon index.html (routes client)."""
        candidate = (_dist / full_path).resolve() if full_path else None
        if candidate and candidate.is_file() and str(candidate).startswith(str(_dist)):
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")
