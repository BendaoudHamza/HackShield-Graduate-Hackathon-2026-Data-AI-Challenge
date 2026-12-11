"""Submit a claim and its attachments for backend analysis."""

import json
import re
import shutil
from collections.abc import AsyncIterator
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from app.core.config import Settings, get_settings
from app.orchestration.claim_coordinator import analyze_claim
from app.schemas.claim_processing import ClaimProcessingResponse

router = APIRouter(prefix="/api/v1/claims", tags=["claims"])

MAX_CLAIM_BYTES = 64 * 1024
MAX_ATTACHMENT_BYTES = 12 * 1024 * 1024
MAX_REQUEST_BYTES = 24 * 1024 * 1024
MAX_ATTACHMENTS = 8
_BASENAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}")


class _RequestTooLarge(MultiPartException):
    pass


class _SubmissionParser(MultiPartParser):
    complete = False

    def on_end(self) -> None:
        self.complete = True


def _http_error(status: int, code: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code})


async def _bounded_body(request: Request) -> AsyncIterator[bytes]:
    size = 0
    try:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_REQUEST_BYTES:
                raise _RequestTooLarge("Multipart body exceeds the upload limit.")
            yield chunk
    except ClientDisconnect:
        raise MultiPartException("Incomplete multipart body.") from None


async def _read_form(request: Request) -> FormData:
    content_type = request.headers.get("content-type", "").split(";", 1)[0]
    if content_type.strip().lower() != "multipart/form-data":
        raise _http_error(415, "multipart_required")
    length = request.headers.get("content-length")
    if length is not None:
        if not length.isascii() or not length.isdecimal():
            raise _http_error(400, "invalid_content_length")
        length = length.lstrip("0") or "0"
        if len(length) > len(str(MAX_REQUEST_BYTES)) or int(length) > MAX_REQUEST_BYTES:
            raise _http_error(413, "request_too_large")
    parser = _SubmissionParser(
        request.headers, _bounded_body(request), max_files=MAX_ATTACHMENTS, max_fields=2,
    )
    try:
        form = await parser.parse()
    except _RequestTooLarge:
        raise _http_error(413, "request_too_large") from None
    except (MultiPartException, MultipartParseError):
        raise _http_error(400, "invalid_multipart") from None
    if not parser.complete:
        await form.close()
        raise _http_error(400, "invalid_multipart")
    return form


def _reject_non_json_number(value: str) -> None:
    raise ValueError("Non-finite values are not permitted in claim JSON.")


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("JSON object keys must be unique.")
    return obj


def _decode_submission(form: FormData) -> tuple[dict[str, Any], list[UploadFile], bool]:
    if set(form) - {"claim", "attachments", "generate_letter"}:
        raise _http_error(422, "unexpected_multipart_field")
    claim_parts = form.getlist("claim")
    if len(claim_parts) != 1 or not isinstance(claim_parts[0], str):
        raise _http_error(422, "claim_json_required")
    if len(claim_parts[0].encode("utf-8")) > MAX_CLAIM_BYTES:
        raise _http_error(413, "claim_json_too_large")
    try:
        raw_claim = json.loads(
            claim_parts[0], parse_constant=_reject_non_json_number, object_pairs_hook=_unique_json_object,
        )
    except (ValueError, RecursionError):
        raise _http_error(422, "invalid_claim_json") from None
    if not isinstance(raw_claim, dict):
        raise _http_error(422, "claim_object_required")
    options = form.getlist("generate_letter")
    if len(options) > 1 or (options and options[0] not in ("true", "false")):
        raise _http_error(422, "invalid_generate_letter")
    files: list[UploadFile] = []
    for entry in form.getlist("attachments"):
        if not isinstance(entry, UploadFile):
            raise _http_error(422, "attachment_file_required")
        if entry.size is None or entry.size > MAX_ATTACHMENT_BYTES:
            raise _http_error(413, "attachment_too_large")
        files.append(entry)
    return raw_claim, files, options == ["true"]


def _attachment_name(value: object) -> str:
    if (
        not isinstance(value, str)
        or not _BASENAME.fullmatch(value)
        or value.endswith(".")
        or PureWindowsPath(value).is_reserved()
    ):
        raise _http_error(422, "invalid_attachment_name")
    return value


def _validate_uploads(claim: dict[str, Any], files: list[UploadFile]) -> list[tuple[str, UploadFile]]:
    declarations = claim.get("attachments", [])
    if not isinstance(declarations, list):
        raise _http_error(422, "invalid_attachment_declarations")
    if len(declarations) > MAX_ATTACHMENTS:
        raise _http_error(413, "too_many_attachments")

    declared: dict[str, str] = {}
    for item in declarations:
        name = _attachment_name(item.get("path") if isinstance(item, dict) else item)
        key = name.casefold()
        if key in declared and declared[key] != name:
            raise _http_error(422, "ambiguous_attachment_name")
        declared[key] = name

    uploads: list[tuple[str, UploadFile]] = []
    seen: set[str] = set()
    for file in files:
        name = _attachment_name(file.filename)
        key = name.casefold()
        if key in seen:
            raise _http_error(422, "duplicate_attachment_upload")
        if declared.get(key) != name:
            raise _http_error(422, "undeclared_attachment_upload")
        seen.add(key)
        uploads.append((name, file))
    return uploads


def _stage_uploads(directory: Path, uploads: list[tuple[str, UploadFile]]) -> None:
    for name, file in uploads:
        with (directory / name).open("xb") as target:
            shutil.copyfileobj(file.file, target, length=64 * 1024)


@router.post(
    "/analyze",
    response_model=ClaimProcessingResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["claim"],
                        "properties": {
                            "claim": {"type": "string", "description": "Claim JSON object as text."},
                            "attachments": {
                                "type": "array", "maxItems": MAX_ATTACHMENTS,
                                "items": {"type": "string", "format": "binary"},
                            },
                            "generate_letter": {"type": "boolean", "default": False},
                        },
                    },
                },
            },
        },
    },
)
async def analyze_submission(
    request: Request, response: Response, settings: Settings = Depends(get_settings),
) -> ClaimProcessingResponse:
    form = await _read_form(request)
    try:
        raw_claim, files, generate_letter = _decode_submission(form)
        uploads = _validate_uploads(raw_claim, files)
        with TemporaryDirectory(prefix="claim-", dir=settings.upload_dir) as directory:
            root = Path(directory)
            await run_in_threadpool(_stage_uploads, root, uploads)
            result = await analyze_claim(
                raw_claim, base_dir=root, allowed_root=root, settings=settings, generate_letter=generate_letter,
            )
        if any(error.code in {"claim_normalization_failed", "claim_validation_failed"} for error in result.errors):
            response.status_code = 422
        return result
    except OSError:
        raise _http_error(503, "claim_storage_unavailable") from None
    except RecursionError:
        raise _http_error(422, "invalid_claim_json") from None
    finally:
        await form.close()
