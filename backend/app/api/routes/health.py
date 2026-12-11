from fastapi import APIRouter

from app.clients.vision_client import VisionServiceClient

router = APIRouter(tags=["health"])


@router.get("/", name="root")
async def root() -> dict[str, str]:
    return {"service": "backend", "status": "healthy", "version": "0.1.0"}


@router.get("/health", name="health")
async def health() -> dict[str, str]:
    return {"service": "backend", "status": "healthy", "version": "0.1.0"}


@router.get("/health/vision", name="vision_health")
async def vision_health() -> dict[str, object]:
    result = await VisionServiceClient().get_health()
    return {
        "service": "backend",
        "dependency": "vision-service",
        "status": "healthy" if result["available"] else "degraded",
        "vision_service": result,
    }
