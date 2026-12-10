"""Offline tests of ``vericlaim.llm.LLMClient`` with a scripted fake provider.

One optional live test calls OpenRouter for real; it runs only when ``VERICLAIM_LIVE_LLM=1``
and an API key is configured in the root ``.env``.
"""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel, Field

from vericlaim.config import Settings, get_settings
from vericlaim.llm import (
    LLMCallError,
    LLMClient,
    LLMOutputError,
    LLMUnavailableError,
    redact,
)
from vericlaim.tracing import Tracer

FAKE_KEY = "sk-or-test-SECRET-0123456789"
MESSAGES = [{"role": "user", "content": "What is 2 + 2?"}]


class Answer(BaseModel):
    """Tiny response model used by the tests."""

    value: int = Field(ge=0)
    reason: str


class HTTPError(Exception):
    """Fake provider error carrying an HTTP status, like LiteLLM exceptions."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _response(content: str, prompt: int = 10, completion: int = 5) -> SimpleNamespace:
    """Build an OpenAI-style response object."""
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion),
    )


class FakeProvider:
    """Async completion function replaying a script of responses, exceptions or delays."""

    def __init__(self, *script: Any) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, float):  # simulate a slow provider
            await asyncio.sleep(item)
            return _response('{"value": 4, "reason": "late"}')
        return _response(item)


def _client(provider: FakeProvider, **overrides: Any) -> LLMClient:
    """Client with isolated settings (no local .env), instant backoff and fixed cost."""
    values: dict[str, Any] = {
        "llm_enabled": True,
        "llm_api_key": FAKE_KEY,
        "llm_max_retries": 2,
        "llm_timeout_s": 0.05,
    } | overrides
    settings = Settings(_env_file=None, **values)  # type: ignore[call-arg]

    async def no_sleep(_: float) -> None:
        return None

    return LLMClient(settings, completion_fn=provider, cost_fn=lambda _: 0.001, sleep_fn=no_sleep)


# --- success paths ------------------------------------------------------------------------------


async def test_valid_json_is_parsed_with_usage() -> None:
    """A valid answer is returned with tokens, cost and 1 attempt."""
    provider = FakeProvider('{"value": 4, "reason": "2+2"}')
    output, usage, attempts = await _client(provider).structured(MESSAGES, Answer)
    assert output == Answer(value=4, reason="2+2")
    assert (usage.prompt_tokens, usage.completion_tokens, attempts) == (10, 5, 1)
    assert usage.cost_usd == pytest.approx(0.001)


async def test_call_parameters_and_schema_instruction() -> None:
    """The provider receives model, key, base URL, timeout, schema and our messages."""
    provider = FakeProvider('{"value": 4, "reason": "ok"}')
    await _client(provider).structured(MESSAGES, Answer)
    call = provider.calls[0]
    assert call["model"] == "openrouter/openai/gpt-4o-mini"
    assert call["api_key"] == FAKE_KEY
    assert call["api_base"] == "https://openrouter.ai/api/v1"
    assert call["response_format"]["json_schema"]["name"] == "Answer"
    system = call["messages"][0]
    assert system["role"] == "system" and "JSON Schema" in system["content"]
    assert call["messages"][1:] == MESSAGES


async def test_markdown_fenced_json_is_accepted() -> None:
    """Models often wrap JSON in ```json fences; they are stripped."""
    provider = FakeProvider('```json\n{"value": 1, "reason": "x"}\n```')
    output, _, _ = await _client(provider).structured(MESSAGES, Answer)
    assert output.value == 1


# --- retries ------------------------------------------------------------------------------------


async def test_invalid_output_is_repaired_on_retry() -> None:
    """An invalid answer triggers a retry that includes the validation error."""
    provider = FakeProvider('{"value": -1}', '{"value": 4, "reason": "fixed"}')
    output, usage, attempts = await _client(provider).structured(MESSAGES, Answer)
    assert output.reason == "fixed" and attempts == 2
    assert usage.prompt_tokens == 20  # usage of both attempts is summed
    repair = provider.calls[1]["messages"][-1]
    assert repair["role"] == "user" and "invalid" in repair["content"]


async def test_always_invalid_output_raises_output_error() -> None:
    """After 1 + LLM_MAX_RETRIES invalid answers, ``LLMOutputError`` is raised."""
    provider = FakeProvider("not json", "{}", '{"value": "four"}')
    with pytest.raises(LLMOutputError) as exc:
        await _client(provider).structured(MESSAGES, Answer)
    assert exc.value.attempts == 3 and len(provider.calls) == 3


async def test_transient_errors_are_retried() -> None:
    """Rate limits and 5xx errors are retried, then the call succeeds."""
    provider = FakeProvider(
        HTTPError(429, "rate limited"),
        HTTPError(503, "unavailable"),
        '{"value": 4, "reason": "ok"}',
    )
    _, _, attempts = await _client(provider).structured(MESSAGES, Answer)
    assert attempts == 3


async def test_timeout_is_retried_then_raises_call_error() -> None:
    """A provider slower than ``LLM_TIMEOUT_S`` times out on every attempt."""
    provider = FakeProvider(1.0, 1.0)
    with pytest.raises(LLMCallError, match="timeout") as exc:
        await _client(provider, llm_max_retries=1).structured(MESSAGES, Answer)
    assert exc.value.attempts == 2


async def test_non_retryable_error_stops_immediately_and_is_redacted() -> None:
    """A 401 is not retried, and the key never appears in the error message."""
    provider = FakeProvider(HTTPError(401, f"invalid key {FAKE_KEY}"), '{"value": 4}')
    with pytest.raises(LLMCallError) as exc:
        await _client(provider).structured(MESSAGES, Answer)
    assert exc.value.attempts == 1 and len(provider.calls) == 1
    assert FAKE_KEY not in str(exc.value)


def test_redact() -> None:
    """Secrets are masked; empty or very short values are ignored."""
    assert redact(f"key={FAKE_KEY}!", [FAKE_KEY, None, ""]) == "key=***!"
    assert redact("abc", ["a"]) == "abc"


# --- availability and fallback ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [({"llm_enabled": False}, "disabled"), ({"llm_api_key": None}, "not configured")],
)
async def test_unavailable_llm_raises_without_calling(
    overrides: dict[str, Any], reason: str
) -> None:
    """Disabled or keyless: no provider call, explicit ``LLMUnavailableError``."""
    provider = FakeProvider()
    client = _client(provider, **overrides)
    assert client.available is False
    with pytest.raises(LLMUnavailableError, match=reason):
        await client.structured(MESSAGES, Answer)
    assert provider.calls == []


async def test_fallback_when_disabled_is_traced() -> None:
    """The fallback output is returned and the trace step is flagged."""
    tracer = Tracer("CLM-TEST")
    client = _client(FakeProvider(), llm_enabled=False)
    with tracer.step("agent.form"):
        result = await client.structured_or_fallback(
            MESSAGES, Answer, lambda: Answer(value=4, reason="rule")
        )
    assert result.used_fallback and result.output.reason == "rule"
    assert result.usage is None and "disabled" in (result.fallback_reason or "")
    step = tracer.finish().steps[0]
    assert step.used_fallback and step.status == "ok"
    assert step.message is not None and "disabled" in step.message


async def test_async_fallback_after_errors_and_validation() -> None:
    """Async fallbacks are awaited; a dict fallback is validated into the model."""
    provider = FakeProvider(HTTPError(500, "boom"), HTTPError(500, "boom"), HTTPError(500, "boom"))

    async def fallback() -> dict[str, Any]:
        return {"value": 0, "reason": "async rule"}

    result = await _client(provider).structured_or_fallback(MESSAGES, Answer, fallback)
    assert result.used_fallback and result.attempts == 3
    assert result.output == Answer(value=0, reason="async rule")


async def test_success_attaches_usage_to_trace() -> None:
    """On success, usage and attempts are attached to the current step."""
    tracer = Tracer("CLM-TEST")
    provider = FakeProvider("nope", '{"value": 4, "reason": "ok"}')
    with tracer.step("agent.arbiter"):
        result = await _client(provider).structured_or_fallback(
            MESSAGES, Answer, lambda: Answer(value=0, reason="unused")
        )
    assert not result.used_fallback
    step = tracer.finish().steps[0]
    assert step.attempts == 2 and step.usage is not None and step.usage.prompt_tokens == 20


# --- optional live test -------------------------------------------------------------------------


@pytest.mark.live
@pytest.mark.skipif(os.getenv("VERICLAIM_LIVE_LLM") != "1", reason="set VERICLAIM_LIVE_LLM=1")
async def test_live_openrouter_call() -> None:
    """Real call to OpenRouter with the key from the root .env (costs a fraction of a cent)."""
    client = LLMClient(get_settings())
    if not client.available:
        pytest.skip(client.unavailable_reason() or "LLM unavailable")
    output, usage, attempts = await client.structured(
        [{"role": "user", "content": "Compute 2 + 2. Give the value and a 3-word reason."}],
        Answer,
        max_tokens=100,
    )
    assert output.value == 4
    assert usage.total_tokens > 0 and attempts >= 1
