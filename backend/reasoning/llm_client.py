"""Async Ollama client for structured, non-thinking local LLM inference."""

from __future__ import annotations

import json
import os
from typing import Any, Optional

import httpx


class OllamaUnavailableError(RuntimeError):
    """Raised when Ollama is unreachable, times out, or returns an invalid response."""


class OllamaClient:
    """Thin async wrapper around Ollama's /api/chat endpoint."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 30.0,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.base_url = (
            base_url or os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434"
        ).rstrip("/")
        self.model = model or os.getenv("LLM_MODEL") or "qwen3.5:4b"
        self.timeout = timeout
        self._client = client

    async def chat(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        format_schema: Optional[dict[str, Any]] = None,
        keep_alive: Optional[str] = None,
    ) -> str:
        """Send a non-streaming, deterministic chat request to Ollama."""
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {"temperature": 0},
        }
        if format_schema is not None:
            payload["format"] = format_schema
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive

        url = f"{self.base_url}/api/chat"
        try:
            if self._client is not None:
                response = await self._client.post(
                    url, json=payload, timeout=self.timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(url, json=payload)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise OllamaUnavailableError(f"Ollama request failed: {exc}") from exc

        if response.status_code != 200:
            raise OllamaUnavailableError(
                f"Ollama returned HTTP {response.status_code}: {response.text[:200]}"
            )

        try:
            data = response.json()
            content = data["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise OllamaUnavailableError(
                f"Invalid Ollama response payload: {exc}"
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise OllamaUnavailableError("Ollama returned empty message content")

        return content

    async def chat_json(
        self,
        prompt: str,
        *,
        format_schema: dict[str, Any],
        system: Optional[str] = None,
        keep_alive: Optional[str] = None,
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
