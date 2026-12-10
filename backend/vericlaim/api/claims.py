"""Claim endpoints: run a dataset case, submit a new claim, list and read stored results.

Every response is built from Pydantic models, so the OpenAPI schema (``/docs``) documents the
exact payloads. Local paths, raw documents and secrets are never returned.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from vericlaim.api.services import Services, get_services
from vericlaim.orchestrator import DecisionSummary, summarize
from vericlaim.schemas import ClaimResult, ClaimTrace, Letter
from vericlaim.storage import StorageError, StoredRun

logger = logging.getLogger(__name__)

router = APIRouter(tags=["claims"])

#: Upload limits of ``POST /claims``.
MAX_FILES = 10
# Literal codes: the Starlette constant names changed across versions.
HTTP_413 = 413
HTTP_422 = 422
MAX_FILE_BYTES = 10 * 1024 * 1024
_CHUNK = 1024 * 1024
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")

Services_ = Annotated[Services, Depends(get_services)]


class CaseInfo(BaseModel):
    """A claim of the versioned datasets that can be run with ``POST /cases/{id}/run``."""

    claim_id: str
    source: Literal["synthetic", "sample"]
    incident_type: str | None = None
    description: str


class ClaimRunResponse(BaseModel):
    """Result of one pipeline run."""

    stored: bool = Field(description="False if the database write failed (result still valid).")
    run_id: int | None = None
    summary: DecisionSummary
    result: ClaimResult


# --- helpers -----------------------------------------------------------------------------------


def _safe_name(filename: str | None, index: int) -> str:
    """File name without directories or unusual characters (never empty)."""
    name = _UNSAFE.sub("_", Path(filename or "").name).strip("._")
    return name or f"attachment-{index}"


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _synthetic_dir(services: Services) -> Path:
    return services.settings.data_dir / "synthetic-dataset"


def _sample_dir(services: Services) -> Path:
    return services.settings.data_dir / "sample-claim"


async def _respond(services: Services, result: ClaimResult) -> ClaimRunResponse:
    """Store the result (a storage failure never changes it) and build the response."""
    stored, run_id = False, None
    try:
        row = await asyncio.to_thread(services.repository.save, result)
        stored, run_id = True, row.run_id
    except StorageError:
        logger.exception("claim %s processed but not stored", result.claim_id)
    return ClaimRunResponse(stored=stored, run_id=run_id, summary=summarize(result), result=result)


def _latest_or_404(services: Services, claim_id: str) -> ClaimResult:
    try:
        result = services.repository.latest(claim_id)
    except StorageError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "storage unavailable") from exc
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no stored result for claim {claim_id}")
    return result


# --- dataset cases -----------------------------------------------------------------------------


@router.get("/cases", response_model=list[CaseInfo])
def list_cases(services: Services_) -> list[CaseInfo]:
    """Claims available in ``data/``: the 4 synthetic cases and the sample claim."""
    cases: list[CaseInfo] = []
    claims_file = _synthetic_dir(services) / "claims.json"
    if claims_file.is_file():
        for record in _read_json(claims_file):
            incident = record.get("incident", {})
            cases.append(
                CaseInfo(
                    claim_id=record["claim_id"],
                    source="synthetic",
                    incident_type=incident.get("type"),
                    description=incident.get("description", ""),
                )
            )
    sample_file = _sample_dir(services) / "claim.json"
    if sample_file.is_file():
        sample = _read_json(sample_file)
        cases.append(
            CaseInfo(
                claim_id=sample["claim_id"],
                source="sample",
                description=sample.get("incident", {}).get("description", ""),
            )
        )
    return cases


@router.post("/cases/{claim_id}/run", response_model=ClaimRunResponse)
async def run_case(claim_id: str, services: Services_) -> ClaimRunResponse:
    """Run the pipeline on one dataset claim and store the result."""
    sample_file = _sample_dir(services) / "claim.json"
    if sample_file.is_file() and _read_json(sample_file).get("claim_id") == claim_id:
        result = await services.pipeline.run_sample(_sample_dir(services))
    else:
        try:
            result = await services.pipeline.run_synthetic(claim_id, _synthetic_dir(services))
        except (KeyError, FileNotFoundError) as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown case {claim_id}") from exc
    return await _respond(services, result)


# --- new claims --------------------------------------------------------------------------------


@router.post(
    "/claims",
    response_model=ClaimRunResponse,
    responses={422: {"model": ClaimRunResponse, "description": "claim rejected at intake"}},
)
async def submit_claim(
    services: Services_,
    claim: Annotated[str, Form(description="Claim JSON (sample or synthetic format).")],
    files: Annotated[list[UploadFile] | None, File(description="Attachments.")] = None,
    claim_format: Annotated[Literal["auto", "sample", "synthetic"], Form(alias="format")] = "auto",
) -> ClaimRunResponse | JSONResponse:
    """Submit a new claim with its attachments and run the pipeline.

    Attachment paths in the claim JSON are matched by **file name** with the uploaded files.
    ``format=auto`` picks ``sample`` when the claim embeds a ``policy`` object, else
    ``synthetic`` (the ``policy_id`` is looked up in ``policies.json``).
    """
    try:
        raw = json.loads(claim)
    except json.JSONDecodeError as exc:
        raise HTTPException(HTTP_422, "claim is not valid JSON") from exc
    if not isinstance(raw, dict):
        raise HTTPException(HTTP_422, "claim must be a JSON object")
    uploads = files or []
    if len(uploads) > MAX_FILES:
        raise HTTPException(HTTP_413, f"at most {MAX_FILES} files per claim")

    folder = services.settings.db_path.parent / "uploads" / uuid.uuid4().hex
    folder.mkdir(parents=True, exist_ok=True)
    for index, upload in enumerate(uploads):
        target = folder / _safe_name(upload.filename, index)
        size = 0
        with target.open("wb") as out:
            while chunk := await upload.read(_CHUNK):
                size += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise HTTPException(
                        HTTP_413,
                        f"{target.name} exceeds {MAX_FILE_BYTES // (1024 * 1024)} MiB",
                    )
                out.write(chunk)

    _rebase_attachments(raw)
    fmt: Literal["sample", "synthetic"] = (
        claim_format
        if claim_format != "auto"
        else ("sample" if isinstance(raw.get("policy"), dict) else "synthetic")
    )
    policies_file = _synthetic_dir(services) / "policies.json"
    policies = _read_json(policies_file) if fmt == "synthetic" and policies_file.is_file() else []
    result = await services.pipeline.run(raw, fmt=fmt, source_dir=folder, policies=policies)
    response = await _respond(services, result)
    if result.decision is None:
        return JSONResponse(
            status_code=HTTP_422,
            content=response.model_dump(mode="json"),
        )
    return response


def _rebase_attachments(raw: dict[str, Any]) -> None:
    """Keep only the file name of each attachment path (uploads are stored flat)."""
    attachments = raw.get("attachments")
    if not isinstance(attachments, list):
        return
    for index, item in enumerate(attachments):
        if isinstance(item, str):
            attachments[index] = _safe_name(item, index)
        elif isinstance(item, dict) and isinstance(item.get("path"), str):
            item["path"] = _safe_name(item["path"], index)


# --- stored results ----------------------------------------------------------------------------


@router.get("/claims", response_model=list[StoredRun])
def list_claims(services: Services_, limit: int = 100) -> list[StoredRun]:
    """Last run of each claim, most recent first."""
    try:
        return services.repository.list_latest(limit=max(1, min(limit, 500)))
    except StorageError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "storage unavailable") from exc


@router.get("/claims/{claim_id}", response_model=ClaimResult)
def get_claim(claim_id: str, services: Services_) -> ClaimResult:
    """Full result of the last run: EvidenceStore, decision, letter, errors, trace."""
    return _latest_or_404(services, claim_id)


@router.get("/claims/{claim_id}/summary", response_model=DecisionSummary)
def get_summary(claim_id: str, services: Services_) -> DecisionSummary:
    """Compact decision (format of ``RESULTS_EXPECTATIONS.md``)."""
    return summarize(_latest_or_404(services, claim_id))


@router.get("/claims/{claim_id}/evidence-store")
def get_evidence_store(claim_id: str, services: Services_) -> dict[str, Any]:
    """EvidenceStore in the official format (``contracts/evidence-store.schema.json``)."""
    store = _latest_or_404(services, claim_id).evidence_store
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "claim rejected before extraction")
    return store.to_contract_dict()


@router.get("/claims/{claim_id}/trace", response_model=ClaimTrace)
def get_trace(claim_id: str, services: Services_) -> ClaimTrace:
    """Steps of the last run: status, latency, attempts, fallback, LLM usage, errors."""
    return _latest_or_404(services, claim_id).trace


@router.get("/claims/{claim_id}/letter", response_model=Letter)
def get_letter(claim_id: str, services: Services_) -> Letter:
    """Letter to the policyholder."""
    letter = _latest_or_404(services, claim_id).letter
    if letter is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no letter: the claim was not decided")
    return letter


@router.get("/claims/{claim_id}/runs", response_model=list[StoredRun])
def get_runs(claim_id: str, services: Services_) -> list[StoredRun]:
    """Every run of one claim, most recent first."""
    try:
        runs = services.repository.history(claim_id)
    except StorageError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "storage unavailable") from exc
    if not runs:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no stored result for claim {claim_id}")
    return runs
