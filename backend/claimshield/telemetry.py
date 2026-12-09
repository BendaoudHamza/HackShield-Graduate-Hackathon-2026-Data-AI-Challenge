"""No request bodies, model inputs, exception messages or headers enter telemetry."""

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
import json
import logging
import os
from uuid import uuid4

from sqlalchemy import insert, update
from sqlalchemy.exc import SQLAlchemyError
from .db import ModelInvocation, engine

scope = ContextVar("operation_scope", default={})
logger = logging.getLogger("uvicorn.error")


# Wire and parser diagnostics can include URLs, file contents or request headers.
# Emit operation status and timing through the application logger instead.
for namespace in (
    "httpx",
    "httpcore",
    "google.genai",
    "langchain_google_genai",
    "langsmith",
    "pypdf",
):
    transport_logger = logging.getLogger(namespace)
    transport_logger.handlers = [logging.NullHandler()]
    transport_logger.propagate = False


@contextmanager
def span(**fields):
    state = {**scope.get(), **fields}
    state.setdefault("trace_id", uuid4().hex)
    token = scope.set(state)
    try:
        yield state
    finally:
        scope.reset(token)


def log(event, **fields):
    logger.info(
        json.dumps({"event": event, **scope.get(), **fields}, separators=(",", ":"))
    )


def price(model, inputs, outputs):
    if inputs is None or outputs is None:
        return None
    try:
        rates = json.loads(os.environ["MODEL_PRICING_JSON"])[model]
        a, b = (
            Decimal(str(rates[k])) for k in ("input_per_million", "output_per_million")
        )
        if not all(n.is_finite() and n >= 0 for n in (a, b)):
            return None
        return (a * inputs + b * outputs) / 1_000_000
    except (InvalidOperation, KeyError, ValueError, TypeError):
        return None


def begin(model, operation, attempt, status="started"):
    state = scope.get()
    if not state or not os.getenv("DATABASE_URL"):
        return None
    try:
        with engine().begin() as conn:
            return conn.scalar(
                insert(ModelInvocation)
                .values(
                    **state,
                    model=model,
                    operation=operation,
                    attempt=attempt,
                    status=status,
                )
                .returning(ModelInvocation.id)
            )
    except SQLAlchemyError:
        log("metric_write_failed")


def finish(row, model, status, elapsed, inputs=None, outputs=None):
    if row is None:
        return
    try:
        with engine().begin() as conn:
            conn.execute(
                update(ModelInvocation)
                .where(ModelInvocation.id == row)
                .values(
                    status=status,
                    duration_ms=elapsed,
                    input_tokens=inputs,
                    output_tokens=outputs,
                    cost_usd=price(model, inputs, outputs),
                )
            )
    except SQLAlchemyError:
        log("metric_write_failed")
