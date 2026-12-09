"""One bounded retry policy for discovery, generation and embedding operations."""

import random
import threading
import time
import httpx
from . import telemetry

_lock = threading.Lock()
_breakers = {}
MAX_ATTEMPTS = 3
COOLDOWN_SECONDS = 30


class InvalidModelOutput(ValueError):
    def __init__(self, usage):
        super().__init__("invalid_model_output")
        self.input_tokens = usage.get("input_tokens")
        self.output_tokens = usage.get("output_tokens")


class CircuitOpen(RuntimeError):
    pass


def transient(exc):
    for _ in range(4):
        code = (
            getattr(exc, "code", None)
            or getattr(exc, "status_code", None)
            or getattr(getattr(exc, "response", None), "status_code", None)
        )
        if isinstance(
            exc, (TimeoutError, ConnectionError, httpx.TransportError)
        ) or code in (408, 429, 500, 502, 503, 504):
            return True
        exc = exc.__cause__
        if exc is None:
            break
    return False


def invoke(model, operation, call):
    """call returns (validated result, reported input tokens, reported output tokens)."""
    key = (model, operation)
    with _lock:
        failures, until = _breakers.get(key, (0, 0))
        opened = until > time.monotonic()
        if until and not opened:
            _breakers[key] = (failures, time.monotonic() + COOLDOWN_SECONDS)
    if opened:
        telemetry.begin(model, operation, 0, "circuit_open")
        raise CircuitOpen("provider_circuit_open")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        row = telemetry.begin(model, operation, attempt)
        start = time.monotonic()
        try:
            value, inputs, outputs = call()
        except Exception as exc:
            retryable = transient(exc)
            telemetry.finish(
                row,
                model,
                "transient_failure" if retryable else "invalid_or_permanent",
                (time.monotonic() - start) * 1000,
                getattr(exc, "input_tokens", None),
                getattr(exc, "output_tokens", None),
            )
            if not retryable or attempt == MAX_ATTEMPTS:
                with _lock:
                    if retryable:
                        count = _breakers.get(key, (0, 0))[0] + 1
                        _breakers[key] = (
                            count,
                            time.monotonic() + COOLDOWN_SECONDS if count >= 2 else 0,
                        )
                    else:
                        _breakers.pop(key, None)
                raise
            time.sleep(random.uniform(0.05, 0.25 * 2 ** (attempt - 1)))
        else:
            telemetry.finish(
                row,
                model,
                "success",
                (time.monotonic() - start) * 1000,
                inputs,
                outputs,
            )
            with _lock:
                _breakers.pop(key, None)
            return value
