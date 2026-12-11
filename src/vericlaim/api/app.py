"""Thin FastAPI HTTP adapter exposing the existing VeriClaim ClaimsPipeline.

Zero business logic is duplicated here: all policy resolution, coverage evaluation,
fraud screening, multimodal analysis, reflection, and routing delegate directly to
``ClaimsPipeline`` and ``PolicyService``.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import (
    BackgroundTasks,
    Body,
    FastAPI,
    File,
    Form,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from vericlaim.agents.image_analysis import (
    ImageAnalysisAgent,
    build_default_multimodal_image_agent,
)
from vericlaim.agents.pdf_analysis import (
    PDFAnalysisAgent,
    build_default_multimodal_pdf_agent,
)
from vericlaim.analysis.llm import LLMBackend, LLMProviderError
from vericlaim.analysis.validator import AgentOutputValidationError
from vericlaim.api.models import (
    APIErrorResponse,
    ClaimRunRecord,
    ClaimSubmissionPayload,
    DashboardSummaryResponse,
    FixtureClaimSummary,
    FixtureListResponse,
    PolicyCatalogItemResponse,
    PolicyListResponse,
    RunExecutionMetadata,
    RunExecutionOptions,
    RunListResponse,
    SystemStatusResponse,
)
from vericlaim.api.store import (
    ALLOWED_UPLOAD_EXTENSION_SET,
    ALLOWED_UPLOAD_EXTENSIONS,
    DEFAULT_MAX_UPLOAD_BYTES,
    RunStore,
    is_valid_attachment_id,
)
from vericlaim.ingestion import load_sample_claim, load_synthetic_claims
from vericlaim.orchestration import (
    AgentOrchestrator,
    ClaimsPipeline,
    LLMRuntimeConfig,
    ShadowEvidenceAgentConfig,
)
from vericlaim.policy import PolicyService
from vericlaim.policy.catalogue import (
    DEFAULT_CONTRACT_PATH,
    DEFAULT_POLICIES_PATH,
    build_declared_coverages,
)
from vericlaim.schemas.claim import (
    AttachmentRef,
    IncidentInfo,
    IngestionError,
    NormalizedClaim,
    PolicyInfo,
)

API_VERSION = "0.1.0"
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DATA_ROOT = _REPO_ROOT / "data"
_DEFAULT_CLAIMS_PATH = _DEFAULT_DATA_ROOT / "synthetic-dataset" / "claims.json"
_DEFAULT_SAMPLE_CLAIM_PATH = _DEFAULT_DATA_ROOT / "sample-claim" / "claim.json"
_DEFAULT_ENV_PATH = _REPO_ROOT / ".env"

_CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

_SECRET_REDACT_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._-]+|\b(?:(?:org|gsk|sk)[_-][A-Za-z0-9_-]+|AIza[A-Za-z0-9_-]+)\b)",
    re.IGNORECASE,
)
_ABS_PATH_REDACT_RE = re.compile(
    r"(?:[A-Za-z]:[\\/][^\s'\"<>|]+|/(?:Users|home|tmp|var|etc|opt|mnt|root)/[^\s'\"<>|]+)"
)


def _sanitize_public_text(text: str) -> str:
    """Redact API keys, bearer tokens, and host absolute filesystem paths from public errors."""
    cleaned = _SECRET_REDACT_RE.sub("[REDACTED]", text)
    cleaned = _ABS_PATH_REDACT_RE.sub("[PATH_REDACTED]", cleaned)
    return cleaned.strip() or "Request failed."


class _APIException(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        error_code: str,
        message: str,
        source_ref: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.status_code = status_code
        self.error = APIErrorResponse(
            error_code=error_code,
            message=_sanitize_public_text(message),
            source_ref=_sanitize_public_text(source_ref) if source_ref else None,
            details=details or {},
        )
        super().__init__(self.error.message)


def _error_response(status_code: int, error: APIErrorResponse) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error.model_dump(mode="json"))


def _probe_live_llm_status(env_path: Path) -> tuple[bool, str | None, str | None]:
    """Safely check server-side live LLM readiness without ever exposing credentials."""
    try:
        cfg = LLMRuntimeConfig.from_env(env_path, mode="live")
        meta = cfg.safe_metadata()
        return (
            True,
            str(meta["model"]) if meta["model"] else None,
            str(meta["base_url"]) if meta["base_url"] else None,
        )
    except LLMProviderError:
        return False, None, None


def _build_pipeline_for_options(
    options: RunExecutionOptions,
    *,
    policy_service: PolicyService,
    env_path: Path,
    llm_backend_factory: Callable[[LLMRuntimeConfig], LLMBackend | None] | None,
    image_agent: ImageAnalysisAgent,
    pdf_agent: PDFAnalysisAgent,
) -> tuple[ClaimsPipeline, str | None]:
    """Construct ClaimsPipeline with server-side LLM config (never falling back silently)."""
    shadow_cfg = ShadowEvidenceAgentConfig(
        enabled=options.shadow_evidence_agent,
        max_tool_rounds=options.max_tool_rounds,
    )
    if options.llm_mode == "deterministic":
        orchestrator = AgentOrchestrator(
            image_agent=image_agent,
            pdf_agent=pdf_agent,
            llm_config=LLMRuntimeConfig.deterministic(),
        )
        return (
            ClaimsPipeline(
                policy_service=policy_service,
                orchestrator=orchestrator,
                early_exit_mode=options.early_exit_mode,
                shadow_evidence_agent_config=shadow_cfg,
            ),
            None,
        )

    # Live mode explicitly requested: validate server env/.env eagerly; never silently fall back!
    live_cfg = LLMRuntimeConfig.from_env(env_path, mode="live")
    if llm_backend_factory is not None:
        injected = llm_backend_factory(live_cfg)
        if injected is None:
            raise LLMProviderError(
                "invalid_input",
                "Live LLM backend factory returned None; no silent deterministic fallback permitted.",
            )
        orchestrator = AgentOrchestrator(
            image_agent=image_agent,
            pdf_agent=pdf_agent,
            llm_backend=injected,
        )
        pipeline = ClaimsPipeline(
            policy_service=policy_service,
            orchestrator=orchestrator,
            early_exit_mode=options.early_exit_mode,
            shadow_evidence_agent_config=shadow_cfg,
        )
    else:
        orchestrator = AgentOrchestrator(
            image_agent=image_agent,
            pdf_agent=pdf_agent,
            llm_config=live_cfg,
        )
        pipeline = ClaimsPipeline(
            policy_service=policy_service,
            orchestrator=orchestrator,
            early_exit_mode=options.early_exit_mode,
            shadow_evidence_agent_config=shadow_cfg,
        )
    return pipeline, live_cfg.model


def _load_official_fixtures(
    *,
    claims_path: Path,
    policies_path: Path,
    sample_claim_path: Path,
    data_root: Path,
) -> dict[str, tuple[NormalizedClaim, str]]:
    """Load official synthetic dataset claims plus sample claim via existing loaders."""
    fixtures: dict[str, tuple[NormalizedClaim, str]] = {}
    for claim in load_synthetic_claims(claims_path, policies_path, allowed_root=data_root):
        fixtures[claim.claim_id] = (claim, "synthetic_dataset")
    if sample_claim_path.is_file():
        sample = load_sample_claim(sample_claim_path, allowed_root=data_root)
        fixtures.setdefault(sample.claim_id, (sample, "sample_claim"))
    return fixtures


def _resolve_policy_info_for_submission(
    payload: ClaimSubmissionPayload,
    policy_service: PolicyService,
) -> tuple[PolicyInfo, bool]:
    """Build PolicyInfo for a submitted NormalizedClaim using PolicyCatalogue or inline fallback."""
    matching_entries = [
        e for e in policy_service.catalogue.entries if e.policy_id == payload.policy_id
    ]
    if matching_entries:
        entry = matching_entries[0]
        return (
            PolicyInfo(
                policy_id=entry.policy_id,
                product=entry.product,
                effective_from=entry.effective_from,
                effective_to=entry.effective_to,
                coverages=list(entry.raw_coverages),
                deductible_eur=entry.deductible_eur,
                source_ref=entry.source_ref,
            ),
            False,
        )
    if payload.inline_policy is not None:
        return (
            PolicyInfo(
                policy_id=payload.policy_id,
                product=payload.inline_policy.product,
                effective_from=payload.inline_policy.effective_from,
                effective_to=payload.inline_policy.effective_to,
                coverages=list(payload.inline_policy.coverages),
                deductible_eur=payload.inline_policy.deductible_eur,
                source_ref=f"submitted#{payload.policy_id}",
            ),
            True,
        )
    # Policy ID not in catalogue and no inline policy: let PolicyService honestly return not_found.
    return (
        PolicyInfo(
            policy_id=payload.policy_id,
            product=None,
            effective_from=None,
            effective_to=None,
            coverages=["unspecified"],
            deductible_eur=0.0,
            source_ref=f"submitted#{payload.policy_id}",
        ),
        False,
    )


def _execute_run_job(
    *,
    run_store: RunStore,
    run_id: str,
    pipeline: ClaimsPipeline,
    claim: NormalizedClaim,
    allow_inline_policy_fallback: bool,
) -> None:
    """Synchronous background job executed in FastAPI's threadpool.

    Transitions run state: ``pending -> running -> completed | failed``.
    Always catches exceptions so runs never remain stuck in ``running``.
    """
    run_store.update_status(run_id, status="running")
    try:
        pipeline_result = pipeline.run(
            claim,
            allow_inline_policy_fallback=allow_inline_policy_fallback,
        )
        serialized = pipeline_result.model_dump(mode="json")
        run_store.update_status(run_id, status="completed", result=serialized)
    except LLMProviderError as exc:
        run_store.update_status(
            run_id,
            status="failed",
            error=APIErrorResponse(
                error_code=exc.error_code,
                message=_sanitize_public_text(exc.message),
                source_ref=_sanitize_public_text(exc.source_ref) if exc.source_ref else None,
            ),
        )
    except AgentOutputValidationError as exc:
        run_store.update_status(
            run_id,
            status="failed",
            error=APIErrorResponse(
                error_code=exc.error_code,
                message=_sanitize_public_text(exc.message),
                source_ref=_sanitize_public_text(exc.source_ref) if exc.source_ref else None,
            ),
        )
    except IngestionError as exc:
        run_store.update_status(
            run_id,
            status="failed",
            error=APIErrorResponse(
                error_code=exc.error_code,
                message=_sanitize_public_text(exc.message),
                source_ref=_sanitize_public_text(exc.source_ref) if exc.source_ref else None,
            ),
        )
    except Exception:  # noqa: BLE001 — fail-closed so no job stays stuck in running
        run_store.update_status(
            run_id,
            status="failed",
            error=APIErrorResponse(
                error_code="internal_error",
                message="Claim pipeline execution failed due to an internal error.",
            ),
        )


def create_app(
    *,
    run_store: RunStore | None = None,
    policy_service: PolicyService | None = None,
    env_path: Path | str | None = None,
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    claims_path: Path = _DEFAULT_CLAIMS_PATH,
    policies_path: Path = DEFAULT_POLICIES_PATH,
    contract_path: Path = DEFAULT_CONTRACT_PATH,
    sample_claim_path: Path = _DEFAULT_SAMPLE_CLAIM_PATH,
    data_root: Path = _DEFAULT_DATA_ROOT,
    llm_backend_factory: Callable[[LLMRuntimeConfig], LLMBackend | None] | None = None,
    image_agent: ImageAnalysisAgent | None = None,
    pdf_agent: PDFAnalysisAgent | None = None,
) -> FastAPI:
    """Create a configured VeriClaim FastAPI application."""
    if max_upload_bytes < 1:
        raise ValueError("max_upload_bytes must be >= 1.")

    owns_store = run_store is None
    store = run_store or RunStore()
    resolved_env_path = Path(env_path) if env_path is not None else _DEFAULT_ENV_PATH
    resolved_policy_service = policy_service or PolicyService.from_files(
        policies_path=policies_path,
        contract_path=contract_path,
    )
    resolved_image_agent = image_agent or build_default_multimodal_image_agent()
    resolved_pdf_agent = pdf_agent or build_default_multimodal_pdf_agent()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        if owns_store:
            store.cleanup()

    fastapi_app = FastAPI(
        title="VeriClaim API",
        version=API_VERSION,
        description=(
            "Thin typed HTTP adapter exposing VeriClaim's deterministic policy, coverage, "
            "fraud, routing, and optional LLM-backed evidence analysis pipeline."
        ),
        lifespan=lifespan,
    )

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=_CORS_ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    # Expose handles on app.state for inspection/testing.
    fastapi_app.state.run_store = store
    fastapi_app.state.policy_service = resolved_policy_service

    # ------------------------------------------------------------------
    # Structured, Secret-Safe Exception Handlers
    # ------------------------------------------------------------------

    @fastapi_app.exception_handler(_APIException)
    async def _handle_api_exception(_req: Request, exc: _APIException) -> JSONResponse:
        return _error_response(exc.status_code, exc.error)

    @fastapi_app.exception_handler(RequestValidationError)
    async def _handle_request_validation(_req: Request, exc: RequestValidationError) -> JSONResponse:
        safe_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": _sanitize_public_text(str(err.get("msg", "Invalid field."))),
                "type": str(err.get("type", "validation_error")),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            APIErrorResponse(
                error_code="invalid_input",
                message="Request payload failed validation.",
                details={"errors": safe_errors},
            ),
        )

    @fastapi_app.exception_handler(ValidationError)
    async def _handle_pydantic_validation(_req: Request, exc: ValidationError) -> JSONResponse:
        safe_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": _sanitize_public_text(str(err.get("msg", "Invalid field."))),
                "type": str(err.get("type", "validation_error")),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            APIErrorResponse(
                error_code="invalid_input",
                message="Data contract validation failed.",
                details={"errors": safe_errors},
            ),
        )

    @fastapi_app.exception_handler(LLMProviderError)
    async def _handle_llm_error(_req: Request, exc: LLMProviderError) -> JSONResponse:
        code = (
            status.HTTP_400_BAD_REQUEST
            if exc.error_code == "invalid_input"
            else status.HTTP_502_BAD_GATEWAY
        )
        return _error_response(
            code,
            APIErrorResponse(
                error_code=exc.error_code,
                message=_sanitize_public_text(exc.message),
                source_ref=_sanitize_public_text(exc.source_ref) if exc.source_ref else None,
            ),
        )

    @fastapi_app.exception_handler(AgentOutputValidationError)
    async def _handle_agent_validation(_req: Request, exc: AgentOutputValidationError) -> JSONResponse:
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            APIErrorResponse(
                error_code=exc.error_code,
                message=_sanitize_public_text(exc.message),
                source_ref=_sanitize_public_text(exc.source_ref) if exc.source_ref else None,
            ),
        )

    @fastapi_app.exception_handler(IngestionError)
    async def _handle_ingestion_error(_req: Request, exc: IngestionError) -> JSONResponse:
        return _error_response(
            status.HTTP_400_BAD_REQUEST,
            APIErrorResponse(
                error_code=exc.error_code,
                message=_sanitize_public_text(exc.message),
                source_ref=_sanitize_public_text(exc.source_ref) if exc.source_ref else None,
            ),
        )

    @fastapi_app.exception_handler(Exception)
    async def _handle_unexpected(_req: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            APIErrorResponse(
                error_code="internal_error",
                message="An unexpected internal server error occurred.",
            ),
        )

    # ------------------------------------------------------------------
    # Endpoints
    # ------------------------------------------------------------------

    @fastapi_app.get("/api/system/status", response_model=SystemStatusResponse)
    def get_system_status() -> SystemStatusResponse:
        live_ok, model_id, base_url = _probe_live_llm_status(resolved_env_path)
        return SystemStatusResponse(
            api_version=API_VERSION,
            live_llm_available=live_ok,
            configured_model=model_id,
            configured_base_url=base_url,
            max_upload_bytes=max_upload_bytes,
            allowed_upload_extensions=ALLOWED_UPLOAD_EXTENSIONS,
        )

    @fastapi_app.get("/api/dashboard/summary", response_model=DashboardSummaryResponse)
    def get_dashboard_summary() -> DashboardSummaryResponse:
        return store.compute_dashboard_summary()

    @fastapi_app.get("/api/policies", response_model=PolicyListResponse)
    def list_policies() -> PolicyListResponse:
        cat = resolved_policy_service.catalogue
        items = [
            PolicyCatalogItemResponse(
                policy_id=entry.policy_id,
                product=entry.product,
                source_policy_version=entry.source_policy_version,
                effective_from=entry.effective_from,
                effective_to=entry.effective_to,
                declared_coverages=list(
                    build_declared_coverages(
                        entry.raw_coverages,
                        clauses=cat.clauses,
                        contract_source_ref=cat.contract_source_ref,
                    )
                ),
                deductible_eur=entry.deductible_eur,
                source_ref=entry.source_ref,
            )
            for entry in cat.entries
        ]
        return PolicyListResponse(
            catalogue_revision=cat.catalogue_revision,
            policy_source_ref=cat.policy_source_ref,
            contract_source_ref=cat.contract_source_ref,
            available_clause_ids=sorted(cat.clauses.keys()),
            policies=items,
        )

    @fastapi_app.get("/api/fixtures/claims", response_model=FixtureListResponse)
    def list_fixture_claims() -> FixtureListResponse:
        fixtures = _load_official_fixtures(
            claims_path=claims_path,
            policies_path=policies_path,
            sample_claim_path=sample_claim_path,
            data_root=data_root,
        )
        summaries = [
            FixtureClaimSummary(
                claim_id=claim.claim_id,
                fixture_kind=kind,  # type: ignore[arg-type]
                policy_id=claim.policy.policy_id,
                incident_date=claim.incident.incident_date,
                incident_type=claim.incident.incident_type,
                location=claim.incident.location,
                description=claim.incident.description,
                declared_amount_eur=claim.declared_amount_eur,
                attachment_names=[att.filename for att in claim.attachments],
            )
            for claim, kind in fixtures.values()
        ]
        return FixtureListResponse(fixtures=summaries, total=len(summaries))

    @fastapi_app.get("/api/runs", response_model=RunListResponse)
    def list_runs(
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> RunListResponse:
        runs, total = store.list_runs(limit=limit, offset=offset)
        return RunListResponse(runs=runs, total=total, limit=limit, offset=offset)

    @fastapi_app.get("/api/runs/{run_id}", response_model=ClaimRunRecord)
    def get_run(run_id: str) -> ClaimRunRecord:
        record = store.get_run(run_id)
        if record is None:
            raise _APIException(
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="not_found",
                message=f"Run '{run_id}' not found.",
            )
        return record

    @fastapi_app.post(
        "/api/runs/fixture/{claim_id}",
        response_model=ClaimRunRecord,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def create_fixture_run(
        claim_id: str,
        background_tasks: BackgroundTasks,
        options: RunExecutionOptions | None = Body(default=None),
    ) -> ClaimRunRecord:
        """Create an asynchronous pipeline run for an official synthetic/sample fixture.

        Returns HTTP 202 with initial ``status='pending'``; frontend polls ``GET /api/runs/{run_id}``.
        """
        effective_options = options or RunExecutionOptions()
        fixtures = _load_official_fixtures(
            claims_path=claims_path,
            policies_path=policies_path,
            sample_claim_path=sample_claim_path,
            data_root=data_root,
        )
        entry = fixtures.get(claim_id)
        if entry is None:
            raise _APIException(
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="not_found",
                message=f"Official fixture claim '{claim_id}' not found.",
            )
        claim, fixture_kind = entry

        # Build pipeline eagerly so incomplete live LLM configuration fails immediately (no silent fallback).
        pipeline, model_id = _build_pipeline_for_options(
            effective_options,
            policy_service=resolved_policy_service,
            env_path=resolved_env_path,
            llm_backend_factory=llm_backend_factory,
            image_agent=resolved_image_agent,
            pdf_agent=resolved_pdf_agent,
        )

        run_id = store.allocate_run_id()
        public_atts, att_handles = store.build_fixture_attachment_handles(
            run_id=run_id,
            claim=claim,
            allowed_root=data_root,
        )
        source_kind = "sample_fixture" if fixture_kind == "sample_claim" else "synthetic_fixture"
        record = store.create_run(
            run_id=run_id,
            claim=claim,
            execution_metadata=RunExecutionMetadata(
                llm_mode=effective_options.llm_mode,
                llm_model=model_id,
                early_exit_mode=effective_options.early_exit_mode,
                shadow_evidence_agent=effective_options.shadow_evidence_agent,
                source_kind=source_kind,
            ),
            attachments=public_atts,
            attachment_handles=att_handles,
        )

        background_tasks.add_task(
            _execute_run_job,
            run_store=store,
            run_id=run_id,
            pipeline=pipeline,
            claim=claim,
            allow_inline_policy_fallback=(fixture_kind == "sample_claim"),
        )
        return record

    @fastapi_app.post(
        "/api/runs/submit",
        response_model=ClaimRunRecord,
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def submit_claim_run(
        background_tasks: BackgroundTasks,
        claim: str = Form(...),
        options: str | None = Form(default=None),
        files: list[UploadFile] = File(default_factory=list),
    ) -> ClaimRunRecord:
        """Accept multipart/form-data claim submission + uploaded files and enqueue a run.

        Returns HTTP 202 with initial ``status='pending'``; frontend polls ``GET /api/runs/{run_id}``.
        """
        try:
            raw_claim = json.loads(claim)
        except json.JSONDecodeError as exc:
            raise _APIException(
                status_code=status.HTTP_400_BAD_REQUEST,
                error_code="invalid_input",
                message=f"Malformed JSON in 'claim' form field: {exc.msg}.",
            ) from exc
        if not isinstance(raw_claim, dict):
            raise _APIException(
                status_code=status.HTTP_400_BAD_REQUEST,
                error_code="invalid_input",
                message="Field 'claim' must be a JSON object.",
            )
        payload = ClaimSubmissionPayload.model_validate(raw_claim)

        if options is not None and options.strip():
            try:
                raw_options = json.loads(options)
            except json.JSONDecodeError as exc:
                raise _APIException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    error_code="invalid_input",
                    message=f"Malformed JSON in 'options' form field: {exc.msg}.",
                ) from exc
            if not isinstance(raw_options, dict):
                raise _APIException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    error_code="invalid_input",
                    message="Field 'options' must be a JSON object.",
                )
            effective_options = RunExecutionOptions.model_validate(raw_options)
        else:
            effective_options = RunExecutionOptions()

        if not files:
            raise _APIException(
                status_code=status.HTTP_400_BAD_REQUEST,
                error_code="invalid_input",
                message="At least one attachment file is required.",
            )

        # Validate live LLM configuration eagerly before writing files to disk.
        pipeline, model_id = _build_pipeline_for_options(
            effective_options,
            policy_service=resolved_policy_service,
            env_path=resolved_env_path,
            llm_backend_factory=llm_backend_factory,
            image_agent=resolved_image_agent,
            pdf_agent=resolved_pdf_agent,
        )

        run_id = store.allocate_run_id()
        sandbox = store.create_run_sandbox(run_id)
        attachment_refs: list[AttachmentRef] = []
        public_atts = []
        att_handles = []

        try:
            for upload in files:
                if not upload.filename or not upload.filename.strip():
                    raise _APIException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        error_code="invalid_input",
                        message="Uploaded attachment is missing a filename.",
                    )
                ext = Path(upload.filename).suffix.lower()
                if ext not in ALLOWED_UPLOAD_EXTENSION_SET:
                    raise _APIException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        error_code="invalid_input",
                        message=(
                            f"Unsupported attachment extension '{ext or 'none'}'. "
                            f"Allowed extensions: {', '.join(ALLOWED_UPLOAD_EXTENSIONS)}."
                        ),
                    )
                content = await upload.read(max_upload_bytes + 1)
                if len(content) > max_upload_bytes:
                    raise _APIException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        error_code="invalid_input",
                        message=(
                            f"Uploaded file exceeds maximum allowed size of {max_upload_bytes} bytes."
                        ),
                    )
                if len(content) == 0:
                    raise _APIException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        error_code="invalid_input",
                        message="Uploaded attachment file must not be empty.",
                    )

                att_ref, pub_meta, handle = store.save_uploaded_file(
                    run_id=run_id,
                    sandbox=sandbox,
                    original_filename=upload.filename,
                    content=content,
                    extension=ext,
                )
                attachment_refs.append(att_ref)
                public_atts.append(pub_meta)
                att_handles.append(handle)
        except Exception:
            shutil.rmtree(sandbox, ignore_errors=True)
            raise

        claim_id = payload.claim_id or f"CLM-WEB-{uuid4().hex[:8].upper()}"
        policy_info, allow_inline = _resolve_policy_info_for_submission(
            payload, resolved_policy_service
        )

        normalized_claim = NormalizedClaim(
            claim_id=claim_id,
            domain="auto",
            declared_at=payload.declared_at,
            reported_by=payload.reported_by,
            incident=IncidentInfo(
                incident_date=payload.incident_date,
                incident_type=payload.incident_type,
                location=payload.location,
                description=payload.description,
            ),
            declared_amount_eur=payload.declared_amount_eur,
            declared_amount_source_ref=f"submitted#{claim_id}/declared_amount_eur",
            source_format="sample_claim" if allow_inline else "synthetic_dataset",
            source_file="submitted-claim.json",
            policy=policy_info,
            attachments=attachment_refs,
        )

        record = store.create_run(
            run_id=run_id,
            claim=normalized_claim,
            execution_metadata=RunExecutionMetadata(
                llm_mode=effective_options.llm_mode,
                llm_model=model_id,
                early_exit_mode=effective_options.early_exit_mode,
                shadow_evidence_agent=effective_options.shadow_evidence_agent,
                source_kind="submitted",
            ),
            attachments=public_atts,
            attachment_handles=att_handles,
        )

        background_tasks.add_task(
            _execute_run_job,
            run_store=store,
            run_id=run_id,
            pipeline=pipeline,
            claim=normalized_claim,
            allow_inline_policy_fallback=allow_inline,
        )
        return record

    @fastapi_app.get("/api/runs/{run_id}/attachments/{attachment_id:path}")
    def get_run_attachment(run_id: str, attachment_id: str) -> Response:
        """Serve a safe read-only preview/download for an attachment belonging to ``run_id``.

        Uses server-generated attachment IDs only; blocks path traversal, cross-run access,
        and executable inline SVG/HTML rendering.
        """
        if not is_valid_attachment_id(attachment_id):
            raise _APIException(
                status_code=status.HTTP_400_BAD_REQUEST,
                error_code="invalid_input",
                message="Invalid attachment identifier.",
            )
        if store.get_run(run_id) is None:
            raise _APIException(
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="not_found",
                message=f"Run '{run_id}' not found.",
            )
        handle = store.get_attachment(run_id, attachment_id)
        if handle is None or not handle.exists:
            raise _APIException(
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="not_found",
                message=f"Attachment '{attachment_id}' not found for run '{run_id}'.",
            )

        resolved = handle.resolved_path.resolve()
        allowed = handle.allowed_root.resolve()
        if not resolved.is_relative_to(allowed) or not resolved.is_file():
            raise _APIException(
                status_code=status.HTTP_404_NOT_FOUND,
                error_code="not_found",
                message="Attachment content is unavailable.",
            )

        data = resolved.read_bytes()
        headers = {
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        }
        if handle.force_download:
            safe_name = handle.display_name.replace('"', "")
            headers["Content-Disposition"] = f'attachment; filename="{safe_name}"'

        return Response(content=data, media_type=handle.media_type, headers=headers)

    return fastapi_app


app = create_app()
