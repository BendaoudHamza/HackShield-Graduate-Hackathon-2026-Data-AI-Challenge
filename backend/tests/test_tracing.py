"""Tests of ``vericlaim.tracing``: step recording, error capture, usage attribution, isolation."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest

from vericlaim.schemas import LLMUsage
from vericlaim.tracing import Tracer, current_step, record_llm_usage


def _fake_clock(step_s: float = 0.1) -> Iterator[float]:
    """Yield a clock advancing by ``step_s`` seconds at each read."""
    t = 0.0
    while True:
        yield t
        t += step_s


def _tracer() -> Tracer:
    """Tracer with a deterministic clock (each step lasts exactly 100 ms)."""
    clock = _fake_clock()
    return Tracer("CLM-TEST", trace_id="tr-test", clock=lambda: next(clock))


def test_ok_step_is_recorded_with_latency() -> None:
    """A step without error is ``ok`` and has the measured latency."""
    tracer = _tracer()
    with tracer.step("agent.form"):
        pass
    (step,) = tracer.steps
    assert step.name == "agent.form"
    assert step.status == "ok"
    assert step.latency_ms == pytest.approx(100)


def test_exception_marks_failed_and_is_reraised() -> None:
    """An exception fails the step with a message, and still propagates."""
    tracer = _tracer()
    with pytest.raises(ValueError), tracer.step("agent.document"):
        raise ValueError("bad pdf")
    (step,) = tracer.steps
    assert step.status == "failed"
    assert step.message == "ValueError: bad pdf"


def test_timeout_marks_timeout() -> None:
    """``TimeoutError`` (also raised by ``asyncio.wait_for``) gives status ``timeout``."""
    tracer = _tracer()
    with pytest.raises(TimeoutError), tracer.step("agent.image"):
        raise TimeoutError
    assert tracer.steps[0].status == "timeout"
    assert tracer.steps[0].message == "timeout"


def test_recorder_fields_and_finish_totals() -> None:
    """Fallback, error state, skip and usage end up in the trace and its totals."""
    tracer = _tracer()
    with tracer.step("agent.form") as step:
        first = LLMUsage(model="m", prompt_tokens=10, completion_tokens=5, cost_usd=0.01)
        second = LLMUsage(model="m", prompt_tokens=1, completion_tokens=1, cost_usd=0.02)
        record_llm_usage(first)
        record_llm_usage(second, attempts=3)
    with tracer.step("agent.image") as step:
        step.mark_fallback("no weights")
        step.set_error("low_quality", "no detection above threshold")
    with tracer.step("agent.audio") as step:
        step.skip("no audio attachment")

    trace = tracer.finish()
    form, image, audio = trace.steps
    assert form.usage is not None and form.usage.total_tokens == 17
    assert form.attempts == 3
    assert image.used_fallback and image.error_state == "low_quality"
    assert audio.status == "skipped"
    assert trace.total_cost_usd == pytest.approx(0.03)
    assert trace.error_states == ["low_quality"]
    assert trace.duration_ms is not None and trace.duration_ms >= 0
    assert tracer.finish().finished_at == trace.finished_at  # finish() is idempotent


def test_usage_outside_a_step_is_ignored() -> None:
    """Recording usage with no active step is a harmless no-op."""
    assert current_step() is None
    record_llm_usage(LLMUsage(model="m", prompt_tokens=1))


def test_long_messages_are_truncated() -> None:
    """Messages are flattened and capped so traces stay small."""
    tracer = _tracer()
    with pytest.raises(RuntimeError), tracer.step("x"):
        raise RuntimeError("line\n" * 200)
    message = tracer.steps[0].message
    assert message is not None and len(message) <= 300 and "\n" not in message


async def test_parallel_steps_keep_their_own_usage() -> None:
    """Concurrent agents (asyncio.gather) each get only their own LLM usage."""
    tracer = Tracer("CLM-TEST")

    async def agent(name: str, tokens: int) -> None:
        with tracer.step(name):
            await asyncio.sleep(0.01)
            record_llm_usage(LLMUsage(model="m", prompt_tokens=tokens))
            await asyncio.sleep(0.01)
            assert current_step() is not None and current_step().name == name  # type: ignore[union-attr]

    await asyncio.gather(agent("a", 1), agent("b", 10), agent("c", 100))
    usage = {s.name: s.usage.prompt_tokens for s in tracer.steps if s.usage}
    assert usage == {"a": 1, "b": 10, "c": 100}
