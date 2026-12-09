"""Provider-agnostic LiteLLM + FreeLLMAPI client with structured outputs and fallback."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from vericlaim.config import Settings, get_settings  # noqa: E402

T = TypeVar("T", bound=BaseModel)

litellm.suppress_debug_info = True


@dataclass(slots=True)
class LLMCallStats:
    """Usage, cost, routing, and timing metadata returned by every LLM invocation."""

    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    model: str = ""
    routed_via: str | None = None
    used_llm: bool = False


class LLMUnavailableError(RuntimeError):
    """Raised when online LLM is disabled, unconfigured, or unreachable."""


def _extract_json_block(raw_text: str) -> str:
    """Strip optional markdown code fences or surrounding prose around JSON objects."""
    stripped = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", stripped, flags=re.DOTALL)
    if fence:
        return fence.group(1)
    brace_start = stripped.find("{")
    brace_end = stripped.rfind("}")
    if brace_start != -1 and brace_end > brace_start:
        return stripped[brace_start : brace_end + 1]
    return stripped


def _extract_routed_via(response: Any) -> str | None:
    """Read X-Routed-Via header exposed by FreeLLMAPI when propagated by LiteLLM."""
    hidden = getattr(response, "_hidden_params", None)
    if isinstance(hidden, dict):
        headers = hidden.get("additional_headers") or hidden.get("response_headers") or {}
        if isinstance(headers, dict):
            for key, val in headers.items():
                if str(key).lower() == "x-routed-via":
                    return str(val)
    return None


def resolve_litellm_model(raw_model: str, api_base: str | None) -> str:
    """Prefix bare model IDs with 'openai/' when routing via an OpenAI-compatible gateway."""
    cleaned = raw_model.strip() or "auto"
    if api_base:
        # When talking to FreeLLMAPI / OpenAI-compatible /v1, use openai/ wire adapter
        known_prefixes = ("openai/", "anthropic/", "gemini/", "groq/", "openrouter/", "ollama/")
        if not cleaned.startswith(known_prefixes):
            return f"openai/{cleaned}"
    return cleaned


class LiteLLMClient:
    """Async LiteLLM client supporting FreeLLMAPI gateways, direct APIs, Vision, and Audio."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def is_enabled(self) -> bool:
        """Whether online LLM calls should be attempted."""
        return self.settings.use_online_llm

    def _effective_api_key(self) -> str:
        key = self.settings.llm_api_key.strip()
        if key:
            return key
        if self.settings.effective_api_base:
            # OpenAI client requires a non-empty string even for local loopback gateways
            return "freellmapi-local"
        return ""

    def _apply_api_key_env(self, model: str, api_key: str) -> None:
        if not api_key:
            return
        lower = model.lower()
        if lower.startswith("gemini/"):
            os.environ.setdefault("GEMINI_API_KEY", api_key)
        elif lower.startswith("groq/"):
            os.environ.setdefault("GROQ_API_KEY", api_key)
        elif lower.startswith("openrouter/"):
            os.environ.setdefault("OPENROUTER_API_KEY", api_key)
        elif lower.startswith("anthropic/"):
            os.environ.setdefault("ANTHROPIC_API_KEY", api_key)
        else:
            os.environ.setdefault("OPENAI_API_KEY", api_key)

    async def _call_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float,
        api_key: str,
        api_base: str | None,
        response_format: Any | None = None,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "api_key": api_key,
        }
        if api_base:
            kwargs["api_base"] = api_base
        if response_format is not None:
            kwargs["response_format"] = response_format

        async with asyncio.timeout(self.settings.llm_timeout_seconds):
            return await litellm.acompletion(**kwargs)

    async def complete_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        model_override: str | None = None,
        image_png_bytes: bytes | None = None,
        temperature: float = 0.0,
    ) -> tuple[T, LLMCallStats]:
        """Call LiteLLM/FreeLLMAPI and parse a Pydantic response with 3-tier JSON cascade."""
        if not self.is_enabled:
            raise LLMUnavailableError("Online LLM disabled or not configured.")

        api_base = self.settings.effective_api_base
        raw_model = model_override or (
            self.settings.effective_vision_model if image_png_bytes else self.settings.llm_model
        )
        model = resolve_litellm_model(raw_model, api_base)
        api_key = self._effective_api_key()
        self._apply_api_key_env(model, api_key)

        user_content: str | list[dict[str, Any]]
        if image_png_bytes is not None:
            b64 = base64.b64encode(image_png_bytes).decode("ascii")
            user_content = [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ]
        else:
            user_content = user_prompt

        schema_hint = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        prompt_with_schema = (
            f"{system_prompt}\n\n"
            "Respond strictly with valid JSON (no markdown commentary) matching schema:\n"
            f"{schema_hint}"
        )

        start = time.perf_counter()
        response: Any | None = None
        last_exc: Exception | None = None

        attempts: list[tuple[str, Any | None]] = [
            (system_prompt, response_model),
            (prompt_with_schema, {"type": "json_object"}),
            (prompt_with_schema, None),
        ]

        for sys_msg, fmt in attempts:
            messages: list[dict[str, Any]] = [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": user_content},
            ]
            try:
                cand = await self._call_completion(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    api_key=api_key,
                    api_base=api_base,
                    response_format=fmt,
                )
                raw_content = cand.choices[0].message.content or ""
                parsed = response_model.model_validate_json(_extract_json_block(raw_content))
                response = cand
                break
            except Exception as exc:
                last_exc = exc
                continue

        if response is None:
            raise LLMUnavailableError(f"LiteLLM structured call failed: {last_exc}") from last_exc

        latency_ms = (time.perf_counter() - start) * 1000.0
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        try:
            cost_usd = float(litellm.completion_cost(completion_response=response) or 0.0)
        except Exception:
            cost_usd = 0.0

        return parsed, LLMCallStats(
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            model=model,
            routed_via=_extract_routed_via(response),
            used_llm=True,
        )

    async def complete_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> tuple[str, LLMCallStats]:
        """Generate grounded plain text (used for draft settlement letters)."""
        if not self.is_enabled:
            raise LLMUnavailableError("Online LLM disabled or not configured.")

        api_base = self.settings.effective_api_base
        model = resolve_litellm_model(self.settings.llm_model, api_base)
        api_key = self._effective_api_key()
        self._apply_api_key_env(model, api_key)

        start = time.perf_counter()
        try:
            response = await self._call_completion(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                api_key=api_key,
                api_base=api_base,
            )
        except Exception as exc:
            raise LLMUnavailableError(f"LiteLLM text completion failed: {exc}") from exc

        latency_ms = (time.perf_counter() - start) * 1000.0
        content = (response.choices[0].message.content or "").strip()
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        try:
            cost_usd = float(litellm.completion_cost(completion_response=response) or 0.0)
        except Exception:
            cost_usd = 0.0

        return content, LLMCallStats(
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            model=model,
            routed_via=_extract_routed_via(response),
            used_llm=True,
        )

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate dense vector embeddings via FreeLLMAPI /v1/embeddings when configured."""
        if not self.is_enabled or not self.settings.effective_api_base:
            raise LLMUnavailableError("Embeddings gateway requires online LLM_API_BASE.")

        url = f"{self.settings.effective_api_base}/embeddings"
        headers = {"Authorization": f"Bearer {self._effective_api_key()}"}
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            res = await client.post(
                url,
                headers=headers,
                json={"model": self.settings.embedding_model, "input": texts},
            )
            if res.status_code != 200:
                raise LLMUnavailableError(f"Embeddings endpoint returned {res.status_code}")
            payload = res.json()
            return [list(item["embedding"]) for item in payload.get("data", [])]

    async def transcribe_audio(self, audio_bytes: bytes, *, filename: str) -> str:
        """Transcribe audio via FreeLLMAPI /v1/audio/transcriptions when configured."""
        if not self.is_enabled or not self.settings.effective_api_base:
            raise LLMUnavailableError("Audio transcription gateway requires online LLM_API_BASE.")

        url = f"{self.settings.effective_api_base}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self._effective_api_key()}"}
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            res = await client.post(
                url,
                headers=headers,
                data={"model": self.settings.audio_model},
                files={"file": (filename, audio_bytes)},
            )
            if res.status_code != 200:
                raise LLMUnavailableError(f"Audio transcription returned {res.status_code}")
            return str(res.json().get("text", "")).strip()
