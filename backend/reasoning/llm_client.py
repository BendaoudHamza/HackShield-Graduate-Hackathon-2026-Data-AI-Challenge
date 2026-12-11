"""Async Ollama client for structured, non-thinking local LLM inference."""

from __future__ import annotations

import json
from typing import Any

import httpx

from backend.config import (
    get_ollama_base_url,
    get_ollama_llm_model,
    get_ollama_num_gpu,
    get_ollama_num_predict,
    get_ollama_think,
    is_offline_mode,
)

_DEFAULT_TIMEOUT = httpx.Timeout(connect=1.5, read=60.0, write=10.0, pool=5.0)


class OllamaUnavailableError(RuntimeError):
    """Raised when Ollama is unreachable, times out, or returns an invalid response."""


def fetch_ollama_models(
    base_url: str | None = None,
    *,
    timeout_s: float = 2.0,
) -> set[str] | None:
    """Return pulled Ollama model names, or None if offline or unreachable."""
    if is_offline_mode():
        return None
    resolved_url = (base_url or get_ollama_base_url()).rstrip("/")
    try:
        resp = httpx.get(f"{resolved_url}/api/tags", timeout=timeout_s)
        if resp.status_code != 200:
            return None
        models = resp.json().get("models", [])
        return {
            str(m.get("name", ""))
            for m in models
            if isinstance(m, dict) and m.get("name")
        }
    except (httpx.RequestError, ValueError):
        return None


async def check_ollama_reachable(
    base_url: str | None = None,
    *,
    timeout_s: float = 0.8,
) -> bool:
    """Return True if local Ollama responds 200 on /api/tags and offline mode is off."""
    if is_offline_mode():
        return False
    resolved_url = (base_url or get_ollama_base_url()).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            resp = await client.get(f"{resolved_url}/api/tags")
            return resp.status_code == 200
    except httpx.RequestError:
        return False


def _build_chat_payload(
    model: str,
    prompt: str,
    *,
    system: str | None,
    format_schema: dict[str, Any] | None,
    keep_alive: str | None,
) -> dict[str, Any]:
    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    options: dict[str, Any] = {
        "temperature": 0.0,
        "num_predict": get_ollama_num_predict(),
    }
    num_gpu = get_ollama_num_gpu()
    if num_gpu is not None:
        options["num_gpu"] = num_gpu

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": get_ollama_think(),
        "options": options,
    }
    if format_schema is not None:
        payload["format"] = format_schema
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    return payload


def _parse_chat_response(response: httpx.Response) -> str:
    if response.status_code != 200:
        raise OllamaUnavailableError(
            f"Ollama returned HTTP {response.status_code}: {response.text[:200]}"
        )
    try:
        content = response.json()["message"]["content"]
    except (ValueError, KeyError, TypeError) as exc:
        raise OllamaUnavailableError(
            f"Invalid Ollama response payload: {exc}"
        ) from exc

    if not isinstance(content, str) or not content.strip():
        raise OllamaUnavailableError("Ollama returned empty message content")
    return content


class OllamaClient:
    """Thin async wrapper around Ollama's /api/chat endpoint."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        client: httpx.AsyncClient | None = None,
        offline: bool = False,
    ) -> None:
        self.base_url = (base_url or get_ollama_base_url()).rstrip("/")
        self.model = model or get_ollama_llm_model()
        self.offline = offline
        if timeout is None:
            self.timeout: httpx.Timeout = _DEFAULT_TIMEOUT
        elif isinstance(timeout, httpx.Timeout):
            self.timeout = timeout
        else:
            val = float(timeout)
            self.timeout = httpx.Timeout(
                connect=min(1.5, val),
                read=val,
                write=min(10.0, val),
                pool=5.0,
            )
        self._client = client

    async def chat(
        self,
        prompt: str,
        *,
        system: str | None = None,
        format_schema: dict[str, Any] | None = None,
        keep_alive: str | None = None,
    ) -> str:
        """Send a non-streaming, deterministic chat request to Ollama."""
        if self.offline or is_offline_mode():
            raise OllamaUnavailableError("Offline mode enabled")
        payload = _build_chat_payload(
            self.model,
            prompt,
            system=system,
            format_schema=format_schema,
            keep_alive=keep_alive,
        )
        url = f"{self.base_url}/api/chat"
        try:
            if self._client is not None:
                response = await self._client.post(
                    url, json=payload, timeout=self.timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(url, json=payload)
        except httpx.RequestError as exc:
            raise OllamaUnavailableError(f"Ollama request failed: {exc}") from exc

        return _parse_chat_response(response)

    async def chat_json(
        self,
        prompt: str,
        *,
        format_schema: dict[str, Any],
        system: str | None = None,
        keep_alive: str | None = None,
    ) -> dict[str, Any]:
        """Request schema-constrained JSON output and parse the returned object."""
        raw = await self.chat(
            prompt,
            system=system,
            format_schema=format_schema,
            keep_alive=keep_alive,
        )
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise OllamaUnavailableError(
                f"Ollama structured output was not valid JSON: {exc}"
            ) from exc

        if not isinstance(parsed, dict):
            raise OllamaUnavailableError("Ollama structured output must be a JSON object")
        return parsed
