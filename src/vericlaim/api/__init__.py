"""Thin FastAPI HTTP adapter exposing the existing VeriClaim ClaimsPipeline."""

from vericlaim.api.app import app, create_app
from vericlaim.api.models import (
    APIErrorResponse,
    AttachmentPublicMetadata,
    ClaimRunRecord,
    ClaimSubmissionPayload,
    ClaimSummary,
    DashboardSummaryResponse,
    FixtureClaimSummary,
    FixtureListResponse,
    PolicyCatalogItemResponse,
    PolicyListResponse,
    RunExecutionMetadata,
    RunExecutionOptions,
    RunListResponse,
    RunStatus,
    SystemStatusResponse,
)
from vericlaim.api.store import RunStore

__all__ = [
    "APIErrorResponse",
    "AttachmentPublicMetadata",
    "ClaimRunRecord",
    "ClaimSubmissionPayload",
    "ClaimSummary",
    "DashboardSummaryResponse",
    "FixtureClaimSummary",
    "FixtureListResponse",
    "PolicyCatalogItemResponse",
    "PolicyListResponse",
    "RunExecutionMetadata",
    "RunExecutionOptions",
    "RunListResponse",
    "RunStatus",
    "RunStore",
    "SystemStatusResponse",
    "app",
    "create_app",
]
