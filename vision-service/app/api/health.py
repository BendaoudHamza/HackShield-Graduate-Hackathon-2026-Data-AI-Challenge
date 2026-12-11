from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from app.core.config import get_settings
from app.inference.engine import MODEL_VERSION

router = APIRouter(tags=["health"])


def health_payload(model_loaded: bool = False) -> dict[str, object]:
    settings = get_settings()
    return {
        "service": "vision-service",
        "status": "healthy",
        "model_loaded": model_loaded,
        "model_available": Path(settings.model_path).is_file(),
        "version": "0.1.0",
    }


@router.get("/", name="root")
async def root(request: Request) -> dict[str, object]:
    return health_payload(getattr(request.app.state, "inference_engine", None) is not None)


@router.get("/health", name="health")
async def health(request: Request) -> dict[str, object]:
    return health_payload(getattr(request.app.state, "inference_engine", None) is not None)


@router.get("/ready", name="readiness")
async def readiness(request: Request) -> dict[str, object]:
    loaded = getattr(request.app.state, "inference_engine", None) is not None
    if not loaded:
        raise HTTPException(status_code=503, detail={"code": "model_not_ready"})
    return {
        **health_payload(True),
        "status": "ready",
        "model_version": MODEL_VERSION,
        "model_load_ms": getattr(request.app.state, "model_load_ms", None),
    }
