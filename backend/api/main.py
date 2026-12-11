"""Versioned VeriClaim FastAPI contract and Sprint 3 business endpoints.

Implemented routes expose the MongoDB-backed Evidence-First pipeline. All
published Sprint 3 routes are executable; unavailable resources return 404 or
503 instead of placeholder responses.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path as FilePath
import os
import secrets
from uuid import uuid4
from typing import Annotated

from fastapi import APIRouter, Body, Depends, FastAPI, Header, HTTPException, Path, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import DuplicateKeyError

from backend.api.schemas import (
    AllowedAttachment,
    AttachmentResponse,
    ClaimAcceptedResponse,
    ClaimDetail,
    ClaimSummary,
    ClaimStatusResponse,
    CreateClaimRequest,
    DocumentRequest,
    EvaluationMetricsResponse,
    FraudAssessmentResponse,
    HealthResponse,
    HumanDecisionRequest,
    ProcessClaimResponse,
    ReviewQueueItem,
)
from backend.evidence.models import (
    AgentEvent,
    AgentResult,
    ContractClause,
    DecisionResult,
    EvidenceRelation,
    EvidenceStore,
    FraudSignal,
    LetterDraft,
    ReviewRecord,
)
from backend.evaluation import evaluate_official_cases
from backend.letter import build_letter
from backend.persistence.client import MongoDatabase
from backend.persistence.config import MongoSettings
from backend.services.persistence import PersistenceService
from backend.services.claim_processing import ClaimProcessingService
from backend.persistence.repositories import OptimisticLockError
from backend.security.uploads import UploadValidationError, validate_and_store_upload
from backend.multimodal.router import router as multimodal_router


def _service(request: Request) -> PersistenceService:
    service = getattr(request.app.state, "persistence", None)
    if service is None:
        raise HTTPException(status_code=503, detail="MongoDB persistence is unavailable")
    return service


router = APIRouter(prefix="/api/v1")
ClaimPathId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,62}$")]


async def _review_principal(
    x_review_token: Annotated[str | None, Header()] = None,
    x_reviewer_id: Annotated[str | None, Header(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,62}$")] = None,
) -> str:
    expected = os.getenv("REVIEW_API_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="review authentication is not configured")
    if not x_review_token or not secrets.compare_digest(x_review_token, expected):
        raise HTTPException(status_code=401, detail="invalid review credentials")
    if not x_reviewer_id:
        raise HTTPException(status_code=403, detail="reviewer identity is required")
    return x_reviewer_id


ReviewPrincipal = Annotated[str, Depends(_review_principal)]


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    return HealthResponse()


@router.post(
    "/claims",
    response_model=ClaimAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["claims"],
)
async def create_claim(request: CreateClaimRequest, http_request: Request) -> ClaimAcceptedResponse:
    try:
        document = await _service(http_request).create_claim(request.claim_id, request.domain, request.form_data)
    except DuplicateKeyError as error:
        raise HTTPException(status_code=409, detail="claim_id already exists") from error
    return ClaimAcceptedResponse(claim_id=document["claim_id"], state=document["status"])


@router.get("/claims", response_model=list[ClaimSummary], tags=["claims"])
async def list_claims(request: Request) -> list[ClaimSummary]:
    documents = await _service(request).claims.list()
    return [ClaimSummary(claim_id=item["claim_id"], domain=item["domain"], state=item["status"], updated_at=item["updated_at"], needs_human_review=item["status"] in {"needs_human_review", "fraud_review"}) for item in documents]


@router.get("/claims/{claim_id}", response_model=ClaimDetail, tags=["claims"])
async def get_claim(claim_id: ClaimPathId, request: Request) -> ClaimDetail:
    item = await _service(request).claims.get(claim_id)
    if item is None:
        raise HTTPException(status_code=404, detail="claim not found")
    return ClaimDetail(claim_id=item["claim_id"], domain=item["domain"], state=item["status"], updated_at=item["updated_at"], form_data=item.get("form_data", {}), attachment_ids=item.get("attachment_ids", []), needs_human_review=item["status"] in {"needs_human_review", "fraud_review"})


@router.get("/attachments/allowed", response_model=list[AllowedAttachment], tags=["claims"])
async def allowed_attachments() -> list[AllowedAttachment]:
    return [
        AllowedAttachment(source_type="image", content_types=["image/jpeg", "image/png", "image/svg+xml"], extensions=[".jpg", ".jpeg", ".png", ".svg"], max_size_bytes=10_485_760),
        AllowedAttachment(source_type="pdf", content_types=["application/pdf", "text/plain"], extensions=[".pdf", ".txt"], max_size_bytes=15_728_640),
        AllowedAttachment(source_type="audio", content_types=["audio/wav", "audio/mpeg", "audio/mp4"], extensions=[".wav", ".mp3", ".m4a"], max_size_bytes=25_165_824),
    ]


@router.post(
    "/claims/{claim_id}/attachments",
    response_model=AttachmentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["claims"],
)
async def upload_attachment(
    claim_id: ClaimPathId,
    content: Annotated[
        bytes,
        Body(
            media_type="application/octet-stream",
            description="Untrusted claim attachment bytes",
        ),
    ],
    x_filename: Annotated[str, Header(min_length=1)],
    request: Request,
) -> AttachmentResponse:
    service = _service(request)
    if await service.claims.get(claim_id) is None:
        raise HTTPException(status_code=404, detail="claim not found")
    try:
        stored = validate_and_store_upload(
            content,
            x_filename,
            request.app.state.upload_root,
        )
    except UploadValidationError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    metadata = {
        "attachment_id": stored.attachment_id,
        "filename": stored.original_filename,
        "content_type": stored.content_type,
        "media_type": stored.media_type,
        "size_bytes": stored.size_bytes,
        "sha256": stored.sha256,
        "storage_ref": stored.stored_path.name,
    }
    try:
        await service.save_attachment(claim_id, metadata)
    except Exception:
        stored.stored_path.unlink(missing_ok=True)
        raise
    return AttachmentResponse(claim_id=claim_id, **{key: metadata[key] for key in AttachmentResponse.model_fields if key != "claim_id"})


@router.get("/claims/{claim_id}/artifacts", response_model=list[AttachmentResponse], tags=["claims"])
async def list_multimodal_artifacts(claim_id: ClaimPathId, request: Request) -> list[AttachmentResponse]:
    if await _service(request).claims.get(claim_id) is None:
        raise HTTPException(status_code=404, detail="claim not found")
    return [
        AttachmentResponse(
            claim_id=claim_id,
            **{key: item[key] for key in AttachmentResponse.model_fields if key != "claim_id"},
        )
        for item in await _service(request).list_attachments(claim_id)
    ]


@router.post(
    "/claims/{claim_id}/process",
    response_model=ProcessClaimResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["pipeline"],
)
async def process_claim(claim_id: ClaimPathId, request: Request) -> ProcessClaimResponse:
    try:
        run_id, state = await ClaimProcessingService(
            _service(request), request.app.state.upload_root
        ).process(claim_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except OptimisticLockError as error:
        raise HTTPException(status_code=409, detail="claim is already processing") from error
    return ProcessClaimResponse(claim_id=claim_id, state=state, run_id=run_id)


@router.get(
    "/claims/{claim_id}/status",
    response_model=ClaimStatusResponse,
    tags=["pipeline"],
)
async def get_claim_status(claim_id: ClaimPathId, request: Request) -> ClaimStatusResponse:
    item = await _service(request).claims.get(claim_id)
    if item is None:
        raise HTTPException(status_code=404, detail="claim not found")
    return ClaimStatusResponse(claim_id=claim_id, state=item["status"], updated_at=item["updated_at"])


@router.get(
    "/claims/{claim_id}/evidence",
    response_model=EvidenceStore,
    tags=["evidence"],
)
async def get_evidence_store(claim_id: ClaimPathId, request: Request) -> EvidenceStore:
    item = await _service(request).evidence.get(claim_id)
    if item is None:
        raise HTTPException(status_code=404, detail="evidence store not found")
    return EvidenceStore.model_validate(
        {key: item[key] for key in EvidenceStore.model_fields if key in item}
    )


@router.get(
    "/claims/{claim_id}/events",
    response_model=list[AgentEvent],
    tags=["observability"],
)
async def get_agent_events(claim_id: ClaimPathId, request: Request) -> list[AgentEvent]:
    return [AgentEvent.model_validate(item) for item in await _service(request).list_events(claim_id)]


@router.get("/claims/{claim_id}/results", response_model=list[AgentResult], tags=["observability"])
async def get_agent_results(claim_id: ClaimPathId, request: Request) -> list[AgentResult]:
    return [
        AgentResult.model_validate({key: item[key] for key in AgentResult.model_fields if key in item})
        for item in await _service(request).list_results(claim_id)
    ]


@router.get(
    "/claims/{claim_id}/relations",
    response_model=list[EvidenceRelation],
    tags=["evidence"],
)
async def get_evidence_relations(claim_id: ClaimPathId, request: Request) -> list[EvidenceRelation]:
    return [
        EvidenceRelation.model_validate(
            {key: item[key] for key in EvidenceRelation.model_fields if key in item}
        )
        for item in await _service(request).list_relations(claim_id)
    ]


@router.get(
    "/claims/{claim_id}/decision",
    response_model=DecisionResult,
    tags=["decision"],
)
async def get_decision(claim_id: ClaimPathId, request: Request) -> DecisionResult:
    item = await _service(request).get_latest_decision(claim_id)
    if item is None:
        raise HTTPException(status_code=404, detail="decision not found")
    return DecisionResult.model_validate(
        {key: item[key] for key in DecisionResult.model_fields if key in item}
    )


@router.get("/claims/{claim_id}/fraud-signals", response_model=list[FraudSignal], tags=["fraud"])
async def get_fraud_signals(claim_id: ClaimPathId, request: Request) -> list[FraudSignal]:
    assessment = await _service(request).get_latest_fraud_assessment(claim_id)
    if assessment is None:
        raise HTTPException(status_code=404, detail="fraud assessment not found")
    return [FraudSignal.model_validate(item) for item in assessment.get("signals", [])]


@router.get("/claims/{claim_id}/fraud-assessment", response_model=FraudAssessmentResponse, tags=["fraud"])
async def get_fraud_assessment(claim_id: ClaimPathId, request: Request) -> FraudAssessmentResponse:
    assessment = await _service(request).get_latest_fraud_assessment(claim_id)
    if assessment is None:
        raise HTTPException(status_code=404, detail="fraud assessment not found")
    return FraudAssessmentResponse(
        claim_id=claim_id,
        risk_level=assessment["risk_level"],
        score=assessment.get("score"),
        signals=[FraudSignal.model_validate(item) for item in assessment.get("signals", [])],
        reason=assessment.get("reason"),
    )


@router.get("/claims/{claim_id}/clauses", response_model=list[ContractClause], tags=["contract"])
async def get_contract_clauses(claim_id: ClaimPathId, request: Request) -> list[ContractClause]:
    stored = await _service(request).evidence.get(claim_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="evidence store not found")
    store = EvidenceStore.model_validate({key: stored[key] for key in EvidenceStore.model_fields if key in stored})
    return [ContractClause(clause_id=item.attributes["clause_id"], title=str(item.attributes.get("clause_title", item.attributes["clause_id"])), text=item.claim, source_ref=item.source_ref) for item in store.evidences if item.source_type.value == "contract"]


@router.get("/claims/{claim_id}/letter", response_model=LetterDraft, tags=["letter"])
async def get_letter(claim_id: ClaimPathId, request: Request) -> LetterDraft:
    service = _service(request)
    stored = await service.get_latest_letter(claim_id)
    if stored is not None:
        return LetterDraft.model_validate({key: stored[key] for key in LetterDraft.model_fields if key in stored})
    item = await service.get_latest_decision(claim_id)
    if item is None:
        raise HTTPException(status_code=404, detail="decision not found")
    decision = DecisionResult.model_validate({key: item[key] for key in DecisionResult.model_fields if key in item})
    return build_letter(decision)


@router.get("/claims/{claim_id}/history", response_model=list[AgentEvent], tags=["observability"])
async def get_claim_history(claim_id: ClaimPathId, request: Request) -> list[AgentEvent]:
    return await get_agent_events(claim_id, request)


@router.get("/evaluation/metrics", response_model=EvaluationMetricsResponse, tags=["evaluation"])
async def get_evaluation_metrics() -> EvaluationMetricsResponse:
    return EvaluationMetricsResponse.model_validate(await evaluate_official_cases())


@router.get(
    "/reviews",
    response_model=list[ReviewQueueItem],
    tags=["review"],
    deprecated=True,
)
async def list_reviews(request: Request, principal: ReviewPrincipal) -> list[ReviewQueueItem]:
    return await list_pending_reviews(request, principal)


@router.get("/reviews/pending", response_model=list[ReviewQueueItem], tags=["review"])
async def list_pending_reviews(request: Request, principal: ReviewPrincipal) -> list[ReviewQueueItem]:
    items = await _service(request).reviews.list({"status": "pending"})
    return [ReviewQueueItem(claim_id=item["claim_id"], route=item.get("route", "human_review"), reasons=[item["reason"]], queued_at=item["created_at"]) for item in items]


@router.get("/reviews/history", response_model=list[ReviewRecord], tags=["review"])
async def list_review_history(request: Request, principal: ReviewPrincipal) -> list[ReviewRecord]:
    items = await _service(request).reviews.list({"status": "completed"})
    return [ReviewRecord.model_validate({key: item[key] for key in ReviewRecord.model_fields if key in item}) for item in items]


@router.post(
    "/reviews/{claim_id}/decision",
    response_model=ReviewRecord,
    tags=["review"],
)
async def submit_human_decision(
    claim_id: ClaimPathId, request: HumanDecisionRequest, http_request: Request, principal: ReviewPrincipal
) -> ReviewRecord:
    if request.reviewer_id != principal:
        raise HTTPException(status_code=403, detail="reviewer identity mismatch")
    if request.decision.claim_id != claim_id:
        raise HTTPException(status_code=422, detail="decision claim_id does not match route claim_id")
    service = _service(http_request)
    previous = await service.get_latest_decision(claim_id)
    before = DecisionResult.model_validate({key: previous[key] for key in DecisionResult.model_fields if key in previous}) if previous else None
    record = ReviewRecord(review_id=f"rev-{uuid4().hex}", claim_id=claim_id, reviewer_id=principal, action="override", reason=request.reason, decision_before=before, decision_after=request.decision)
    await service.record_completed_review(record)
    await service.append_decision(request.decision)
    await service.save_letter(build_letter(request.decision))
    await service.resolve_pending_reviews(claim_id)
    claim = await service.claims.get(claim_id)
    if claim is not None:
        final_status = {"automatic": "completed", "human_review": "needs_human_review", "fraud_review": "fraud_review"}[request.decision.route.value]
        await service.claims.update(claim_id, {"status": final_status}, claim["version"])
    return record


@router.post(
    "/reviews/{claim_id}/request-documents",
    response_model=ReviewRecord,
    tags=["review"],
)
async def request_documents(claim_id: ClaimPathId, request: DocumentRequest, http_request: Request, principal: ReviewPrincipal) -> ReviewRecord:
    if request.reviewer_id != principal:
        raise HTTPException(status_code=403, detail="reviewer identity mismatch")
    record = ReviewRecord(review_id=f"rev-{uuid4().hex}", claim_id=claim_id, reviewer_id=principal, action="request_documents", reason=request.reason, requested_documents=request.requested_documents)
    service = _service(http_request)
    await service.record_completed_review(record)
    await service.resolve_pending_reviews(claim_id)
    await service.ensure_pending_review(claim_id, "human_review", request.reason, request.requested_documents)
    return record


def create_app(settings: MongoSettings | None = None, upload_root: FilePath | None = None) -> FastAPI:
    resolved_settings = settings or MongoSettings()
    resolved_upload_root = (upload_root or FilePath(os.getenv("UPLOAD_STORAGE_ROOT", FilePath(__file__).resolve().parents[2] / "var" / "uploads"))).resolve()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        mongo = MongoDatabase(resolved_settings)
        await mongo.connect()
        application.state.mongo = mongo
        application.state.persistence = PersistenceService(mongo.db)
        application.state.upload_root = resolved_upload_root
        try:
            yield
        finally:
            await mongo.close()

    application = FastAPI(
        title="VeriClaim API",
        version="1.1.0",
        description=(
            "Evidence-First claim decision API. Example schemas are contracts, "
            "not proof of executed decisions."
        ),
        lifespan=lifespan,
    )
    cors_origins = [item.strip() for item in os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if item.strip()]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "x-filename", "x-review-token", "x-reviewer-id"],
    )
    application.include_router(router)
    application.include_router(multimodal_router)
    return application


app = create_app()
