"""FastAPI application factory, the ``/health`` endpoint and the claim routes.

Run locally with::

    uvicorn vericlaim.api.main:app --reload
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from vericlaim import __version__
from vericlaim.api.claims import router as claims_router
from vericlaim.api.reference import router as reference_router
from vericlaim.api.services import Services
from vericlaim.config import Settings, get_settings
from vericlaim.orchestrator import Pipeline
from vericlaim.storage import ClaimRepository


class LLMStatus(BaseModel):
    """Public LLM status. Deliberately contains no key, URL credentials or token."""

    enabled: bool = Field(description="LLM_ENABLED switch value.")
    configured: bool = Field(description="True if enabled and an API key is set.")
    model: str = Field(description="Configured LiteLLM model identifier.")


class ResourceStatus(BaseModel):
    """Presence of the files the pipeline depends on (booleans only, no local paths)."""

    data_dir: bool
    contract: bool
    schema_file: bool = Field(alias="schema", serialization_alias="schema")
    yolo_weights: bool

    model_config = {"populate_by_name": True}


class HealthResponse(BaseModel):
    """Payload returned by ``GET /health``."""

    status: str = Field(description="'ok' if all mandatory resources exist, else 'degraded'.")
    version: str
    llm: LLMStatus
    resources: ResourceStatus


def build_health(settings: Settings) -> HealthResponse:
    """Compute the health payload from settings without exposing any secret or path."""
    resources = ResourceStatus(
        data_dir=settings.data_dir.is_dir(),
        contract=settings.contract_path.is_file(),
        schema_file=settings.schema_path.is_file(),
        yolo_weights=settings.yolo_weights_path.is_file(),
    )
    # YOLO weights are optional: the image agent has a degraded mode without them.
    mandatory_ok = resources.data_dir and resources.contract and resources.schema_file
    return HealthResponse(
        status="ok" if mandatory_ok else "degraded",
        version=__version__,
        llm=LLMStatus(
            enabled=settings.llm_enabled,
            configured=settings.llm_configured,
            model=settings.llm_model,
        ),
        resources=resources,
    )


def create_app(
    settings: Settings | None = None,
    *,
    pipeline: Pipeline | None = None,
    repository: ClaimRepository | None = None,
) -> FastAPI:
    """Build the FastAPI application.

    Args:
        settings: Optional settings override (used by tests); defaults to :func:`get_settings`.
        pipeline: Optional pipeline override (tests); created on the first claim otherwise.
        repository: Optional repository override (tests); opened on first use otherwise.

    Returns:
        A configured :class:`fastapi.FastAPI` instance.
    """
    cfg = settings or get_settings()
    app = FastAPI(
        title="VeriClaim API",
        version=__version__,
        description="Evidence-grounded triage and arbitration of auto insurance claims.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        """Liveness/readiness probe. Never returns secrets or filesystem paths."""
        return build_health(cfg)

    app.state.services = Services(cfg, pipeline=pipeline, repository=repository)
    app.include_router(claims_router)
    app.include_router(reference_router)
    return app


app: FastAPI = create_app()
