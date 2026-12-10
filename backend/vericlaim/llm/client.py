"""LLM gateway: LiteLLM -> OpenRouter with structured output, retries, cost and fallback.

Every agent talks to language models through :class:`LLMClient`:

* :meth:`LLMClient.structured` returns an instance of a Pydantic model or raises a typed error;
* :meth:`LLMClient.structured_or_fallback` never raises for LLM problems: on any failure it
  runs the caller's deterministic fallback and reports why.

Token usage and cost are attached to the current trace step automatically.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ValidationError

from vericlaim.config import Settings, get_settings
from vericlaim.llm.errors import (
    LLMCallError,
    LLMError,
    LLMOutputError,
    LLMUnavailableError,
    redact,
)
from vericlaim.schemas import LLMUsage
from vericlaim.tracing import current_step, record_llm_usage

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

Message = dict[str, Any]
CompletionFn = Callable[..., Awaitable[Any]]
CostFn = Callable[[Any], float]
SleepFn = Callable[[float], Awaitable[None]]
FallbackFn = Callable[[], T | Awaitable[T]]

#: HTTP statuses that retrying cannot fix (bad request, auth, payment, permission, not found).
NON_RETRYABLE_STATUS = frozenset({400, 401, 402, 403, 404, 422})

#: Base delay of the exponential backoff between attempts, in seconds.
BACKOFF_BASE_S = 0.5

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    """Outcome of :meth:`LLMClient.structured_or_fallback`."""

    output: T
    used_fallback: bool
    attempts: int
    usage: LLMUsage | None
    latency_ms: float
    fallback_reason: str | None = None


def _default_completion() -> CompletionFn:
    """Return ``litellm.acompletion`` (imported lazily: litellm is slow to import)."""
    import litellm

    return litellm.acompletion


def _default_cost(response: Any) -> float:
    """Estimate the cost of a response with LiteLLM's pricing table (0.0 if unknown)."""
    import litellm

    try:
        return float(litellm.completion_cost(completion_response=response) or 0.0)
    except Exception:  # unknown model price: cost is reported as 0 rather than failing
        logger.debug("cost unknown for this response; reporting 0.0")
        return 0.0


def _parse_json(content: str | None) -> Any:
    """Parse model output as JSON, tolerating Markdown code fences."""
    if not content:
        raise ValueError("empty response")
    match = _FENCE.match(content)
    return json.loads(match.group(1) if match else content)


def _schema_instruction(response_model: type[BaseModel]) -> Message:
    """System message asking for JSON matching the response model's schema."""
    schema = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
    return {
        "role": "system",
        "content": (
            "Answer with a single JSON object, without any text before or after it, "
            f"that validates against this JSON Schema:\n{schema}"
        ),
    }


class LLMClient:
    """Async client for structured LLM calls with timeouts, retries and fallback."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        completion_fn: CompletionFn | None = None,
        cost_fn: CostFn | None = None,
        sleep_fn: SleepFn = asyncio.sleep,
    ) -> None:
        """Create a client.

        Args:
            settings: Configuration; defaults to :func:`get_settings`.
            completion_fn: Async completion function (default ``litellm.acompletion``);
                injected by tests to avoid network calls.
            cost_fn: Cost estimator taking the raw response (default LiteLLM pricing).
            sleep_fn: Async sleep used for backoff (injectable for fast tests).
        """
        self.settings = settings or get_settings()
        self._completion_fn = completion_fn
        self._cost_fn = cost_fn or _default_cost
        self._sleep = sleep_fn

    # --- status ---------------------------------------------------------------------------

    @property
    def available(self) -> bool:
        """True if calls will be attempted (enabled and an API key is set)."""
        return self.settings.llm_configured

    def unavailable_reason(self) -> str | None:
        """Why the LLM cannot be used, or ``None`` if it can."""
        if not self.settings.llm_enabled:
            return "LLM disabled (LLM_ENABLED=false)"
        if not self.settings.llm_configured:
            return "LLM not configured (LLM_API_KEY is empty)"
        return None

    def _secret(self) -> str | None:
        """The raw API key (only for the provider call and for redaction)."""
        key = self.settings.llm_api_key
        return key.get_secret_value() if key else None

    # --- core call ------------------------------------------------------------------------

    async def structured(
        self,
        messages: Sequence[Message],
        response_model: type[T],
        *,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> tuple[T, LLMUsage, int]:
        """Call the LLM and return an instance of ``response_model``.

        Transient failures (timeouts, network, 5xx, rate limits) and invalid outputs are
        retried up to ``LLM_MAX_RETRIES`` times with exponential backoff. After an invalid
        output, the next attempt includes the validation errors so the model can repair it.

        Args:
            messages: Chat messages (``role``/``content`` dicts).
            response_model: Pydantic model the answer must validate against.
            temperature: Sampling temperature (0 = most deterministic).
            max_tokens: Optional completion token limit.

        Returns:
            ``(output, usage, attempts)``; usage sums all attempts.

        Raises:
            LLMUnavailableError: LLM disabled or no API key.
            LLMCallError: Provider failure after all retries, or a non-retryable error.
            LLMOutputError: Output still invalid after all retries.
        """
        reason = self.unavailable_reason()
        if reason:
            raise LLMUnavailableError(reason)

        cfg = self.settings
        completion = self._completion_fn or _default_completion()
        conversation: list[Message] = [_schema_instruction(response_model), *messages]
        max_attempts = 1 + cfg.llm_max_retries
        total = LLMUsage(model=cfg.llm_model)
        last_error = "no attempt made"
        output_invalid = False

        for attempt in range(1, max_attempts + 1):
            if attempt > 1:
                await self._sleep(BACKOFF_BASE_S * 2 ** (attempt - 2))
            try:
                response = await asyncio.wait_for(
                    completion(
                        model=cfg.llm_model,
                        messages=conversation,
                        api_key=self._secret(),
                        api_base=cfg.llm_base_url,
                        timeout=cfg.llm_timeout_s,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        response_format={
                            "type": "json_schema",
                            "json_schema": {
                                "name": response_model.__name__,
                                "schema": response_model.model_json_schema(),
                            },
                        },
                        drop_params=True,
                        num_retries=0,
                    ),
                    timeout=cfg.llm_timeout_s,
                )
            except TimeoutError:
                last_error, output_invalid = f"timeout after {cfg.llm_timeout_s}s", False
                logger.warning("LLM attempt %d/%d: %s", attempt, max_attempts, last_error)
                continue
            except Exception as exc:
                last_error = redact(f"{type(exc).__name__}: {exc}", [self._secret()])
                output_invalid = False
                status = getattr(exc, "status_code", None)
                logger.warning("LLM attempt %d/%d failed: %s", attempt, max_attempts, last_error)
                if status in NON_RETRYABLE_STATUS:
                    raise LLMCallError(last_error, attempt) from None
                continue

            total = self._add_usage(total, response)
            content = self._content(response)
            try:
                output = response_model.model_validate(_parse_json(content))
            except (ValueError, ValidationError) as exc:
                last_error, output_invalid = f"invalid output: {exc}", True
                logger.warning("LLM attempt %d/%d: invalid output", attempt, max_attempts)
                conversation = [
                    *conversation,
                    {"role": "assistant", "content": content or ""},
                    {
                        "role": "user",
                        "content": "Your previous answer was invalid:\n"
                        f"{str(exc)[:2000]}\nReturn only the corrected JSON object.",
                    },
                ]
                continue

            record_llm_usage(total, attempt)
            return output, total, attempt

        record_llm_usage(total, max_attempts)
        if output_invalid:
            raise LLMOutputError(last_error, max_attempts)
        raise LLMCallError(last_error, max_attempts)

    async def structured_or_fallback(
        self,
        messages: Sequence[Message],
        response_model: type[T],
        fallback: FallbackFn[T],
        **kwargs: Any,
    ) -> LLMResult[T]:
        """Like :meth:`structured`, but run ``fallback`` instead of raising on LLM errors.

        The fallback output is validated against ``response_model`` too. The current trace
        step (if any) is marked ``used_fallback`` with the reason.
        """
        start = time.perf_counter()
        try:
            output, usage, attempts = await self.structured(messages, response_model, **kwargs)
        except LLMError as exc:
            reason = str(exc)
            attempts = getattr(exc, "attempts", 0)
            result = fallback()
            value = await result if inspect.isawaitable(result) else result
            value = response_model.model_validate(value)
            step = current_step()
            if step is not None:
                step.mark_fallback(f"fallback: {reason}")
            return LLMResult(
                output=value,
                used_fallback=True,
                attempts=attempts,
                usage=None,
                latency_ms=(time.perf_counter() - start) * 1000,
                fallback_reason=reason,
            )
        return LLMResult(
            output=output,
            used_fallback=False,
            attempts=attempts,
            usage=usage,
            latency_ms=(time.perf_counter() - start) * 1000,
        )

    # --- helpers --------------------------------------------------------------------------

    @staticmethod
    def _content(response: Any) -> str | None:
        """Extract the assistant text of an OpenAI-style response."""
        try:
            return response.choices[0].message.content
        except (AttributeError, IndexError, KeyError, TypeError):
            return None

    def _add_usage(self, total: LLMUsage, response: Any) -> LLMUsage:
        """Add the tokens and cost of ``response`` to ``total``."""
        usage = getattr(response, "usage", None)
        prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion = int(getattr(usage, "completion_tokens", 0) or 0)
        return LLMUsage(
            model=total.model,
            prompt_tokens=total.prompt_tokens + prompt,
            completion_tokens=total.completion_tokens + completion,
            cost_usd=total.cost_usd + max(self._cost_fn(response), 0.0),
        )
