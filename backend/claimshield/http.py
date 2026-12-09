import logging
import os
import re

from . import telemetry
from time import monotonic

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers

from .intake import MAX_REQUEST_BYTES

log = logging.getLogger("uvicorn.error")


class BodyLimit:
    """Bound the incoming stream before multipart files spool to disk."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        length = Headers(scope=scope).get("content-length")
        if length and length.isdecimal() and int(length) > MAX_REQUEST_BYTES:
            response = JSONResponse({"detail": "request_too_large"}, status_code=413)
            return await response(scope, receive, send)
        total = 0

        async def limited_receive():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > MAX_REQUEST_BYTES:
                raise HTTPException(413, "request_too_large")
            return message

        await self.app(scope, limited_receive, send)


async def validation_error(request: Request, exc: RequestValidationError):
    # Field locations are sufficient for clients. Raw inputs can include private content.
    return JSONResponse(
        {"detail": [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]},
        status_code=422,
    )


async def bind_trace(request: Request):
    state = telemetry.scope.get()
    cid = request.path_params.get("claim_id") or request.path_params.get("cid")
    if cid and (
        not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", cid)
        or cid == os.getenv("GEMINI_API_KEY")
        or cid in request.headers.get("authorization", "")
        or cid == request.cookies.get("claimshield_session")
    ):
        cid = None
    state.update(
        claim_id=cid, agent=getattr(request.scope.get("route"), "path", "http")
    )


async def request_log(request: Request, call_next):
    started = monotonic()
    with telemetry.span(agent="http") as context:
        try:
            response = await call_next(request)
        except Exception:
            telemetry.log("request_failed")
            response = JSONResponse({"detail": "internal_error"}, status_code=500)
        if response.status_code in (401, 403, 404):
            context["claim_id"] = None
        if request.url.path.startswith("/portal-api/"):
            response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Trace-ID"] = context["trace_id"]
        telemetry.log(
            "http_request",
            method=request.method,
            status=response.status_code,
            duration_ms=round((monotonic() - started) * 1000, 2),
        )
        return response


async def storage_unavailable(request: Request, exc: Exception):
    log.warning("database connection unavailable")
    return JSONResponse({"detail": "storage_unavailable"}, status_code=503)


async def invalid_storage_value(request: Request, exc: Exception):
    return JSONResponse({"detail": "invalid_input"}, status_code=422)
