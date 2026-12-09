import logging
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
    return JSONResponse({"detail": [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]}, status_code=422)


async def request_log(request: Request, call_next):
    started = monotonic()
    response = await call_next(request)
    route = request.scope.get("route")
    log.info("method=%s route=%s status=%s duration_ms=%.1f", request.method,
             getattr(route, "path", "unmatched"), response.status_code, (monotonic() - started) * 1000)
    return response


async def storage_unavailable(request: Request, exc: Exception):
    log.warning("database connection unavailable")
    return JSONResponse({"detail": "storage_unavailable"}, status_code=503)


async def invalid_storage_value(request: Request, exc: Exception):
    return JSONResponse({"detail": "invalid_input"}, status_code=422)
