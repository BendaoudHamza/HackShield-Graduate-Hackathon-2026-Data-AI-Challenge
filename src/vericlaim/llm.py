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
import uuid
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from vericlaim.config import Settings

_PROVIDER_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "opencode": "https://opencode.ai/zen/go/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "mistral": "https://api.mistral.ai/v1",
}

_DEFAULT_BASE_URL = _PROVIDER_BASE_URLS["openai"]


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
        self._session_id = settings.llm_session_id or uuid.uuid4().hex

    @property
    def available(self) -> bool:
        return self.settings.llm_enabled

    def _base_url(self) -> str:
        configured = self.settings.llm_base_url.strip()
        if configured:
            return configured.rstrip("/")
        provider = self.settings.llm_provider.strip().lower()
        return _PROVIDER_BASE_URLS.get(provider, _DEFAULT_BASE_URL)

    def _headers(self) -> dict[str, str]:
        """Request headers, including provider-specific extras.

        OpenCode's Zen/Go gateway rejects requests without a stable
        ``x-opencode-session`` value (400 MissingSessionID), so it is injected
        automatically for that provider or any ``opencode.ai/zen`` base URL.
        Additional headers can be supplied as a JSON object, which covers gateways
        that authenticate through a custom header (for example Azure's ``api-key``).
        """
        headers = {"Authorization": f"Bearer {self.settings.llm_api_key}"}

        raw_extra = self.settings.llm_extra_headers.strip()
        if raw_extra:
            try:
                extra = json.loads(raw_extra)
            except json.JSONDecodeError as exc:
                raise LLMError(
                    f"LLM_EXTRA_HEADERS is not valid JSON: {exc}"
                ) from exc
            if not isinstance(extra, dict):
                raise LLMError("LLM_EXTRA_HEADERS must be a JSON object")
            for key, value in extra.items():
                headers[str(key)] = str(value)

        parsed = urlparse(self._base_url())
        host = parsed.hostname or ""
        provider = self.settings.llm_provider.strip().lower()
        if provider == "opencode" or (
            host.endswith("opencode.ai") and "/zen" in parsed.path
        ):
            headers.setdefault("x-opencode-session", self._session_id)
        return headers

    def _endpoint(self) -> str:
        url = f"{self._base_url()}/chat/completions"
        query = self.settings.llm_query.strip().lstrip("?")
        return f"{url}?{query}" if query else url

    def complete_json(self, system: str, user: str) -> LLMCompletion:
        """Request one completion and return its raw content and token usage."""
        if not self.available:
            raise LLMUnavailable("no language-model provider configured")

        url = self._endpoint()
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
        }
        headers = self._headers()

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
