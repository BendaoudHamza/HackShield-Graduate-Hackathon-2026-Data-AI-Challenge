"""Provider-agnostic chat completion client.

The client speaks the OpenAI chat-completions protocol, so any compatible endpoint
works (OpenAI, OpenRouter, Ollama's /v1, ...). It is optional: with no key or model
configured it reports itself unavailable and callers use their deterministic paths.
Transport errors and 429/5xx responses are retried with short backoff; other provider
errors surface immediately.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

from vericlaim.config import Settings


class LLMError(RuntimeError):
    """A provider call failed."""


class LLMUnavailable(LLMError):
    """No language-model provider is configured."""


@dataclass
class LLMCompletion:
    """One completion with its token usage."""

    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


def strip_code_fence(text: str) -> str:
    """Remove a surrounding markdown code fence, if present."""
    cleaned = text.strip()
    if not cleaned.startswith("```"):
        return cleaned
    lines = cleaned.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def parse_json_content(completion: LLMCompletion) -> dict:
    """Parse the JSON object contained in a completion."""
    return json.loads(strip_code_fence(completion.content))


class LLMClient:
    """Minimal structured-output client over the OpenAI-compatible protocol."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport

    @property
    def available(self) -> bool:
        return self.settings.llm_enabled

    def complete_json(self, system: str, user: str) -> LLMCompletion:
        """Request one completion and return its raw content and token usage."""
        if not self.available:
            raise LLMUnavailable("no language-model provider configured")

        base = (
            self.settings.llm_base_url or "https://api.openai.com/v1"
        ).rstrip("/")
        url = f"{base}/chat/completions"
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
        }
        headers = {"Authorization": f"Bearer {self.settings.llm_api_key}"}

        last_error = "provider call failed"
        attempts = 3
        for attempt in range(attempts):
            try:
                with httpx.Client(
                    timeout=self.settings.llm_timeout_s,
                    transport=self._transport,
                ) as client:
                    response = client.post(url, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                last_error = f"transport error: {exc}"
            else:
                if response.status_code == 200:
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                    usage = data.get("usage") or {}
                    return LLMCompletion(
                        content=content,
                        prompt_tokens=int(usage.get("prompt_tokens", 0)),
                        completion_tokens=int(usage.get("completion_tokens", 0)),
                    )
                if response.status_code == 429 or response.status_code >= 500:
                    last_error = f"http {response.status_code}"
                else:
                    raise LLMError(
                        f"provider error {response.status_code}: "
                        f"{response.text[:200]}"
                    )
            if attempt < attempts - 1:
                time.sleep(1.0 if attempt == 0 else 3.0)
        raise LLMError(last_error)
