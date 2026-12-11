"""Tests for the language-model client headers and parsing."""

import httpx
import pytest

from vericlaim.config import Settings
from vericlaim.llm import (
    LLMClient,
    LLMCompletion,
    LLMError,
    LLMUnavailable,
    parse_json_content,
    strip_code_fence,
)


def _completion_response(content: str = '{"ok": true}') -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3},
        },
    )


def _settings(**overrides) -> Settings:
    values = {
        "llm_api_key": "test-key",
        "llm_model": "test-model",
        "llm_base_url": "",
        "llm_session_id": "",
    }
    values.update(overrides)
    return Settings(**values)


def test_standard_provider_headers():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers.get("authorization")
        seen["session"] = request.headers.get("x-opencode-session")
        return _completion_response()

    client = LLMClient(_settings(), transport=httpx.MockTransport(handler))
    completion = client.complete_json("system", "user")

    assert seen["authorization"] == "Bearer test-key"
    assert seen["session"] is None
    assert completion.prompt_tokens == 7
    assert completion.completion_tokens == 3


def test_opencode_zen_sends_stable_session_header():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("x-opencode-session"))
        return _completion_response()

    client = LLMClient(
        _settings(
            llm_base_url="https://opencode.ai/zen/go/v1",
            llm_session_id="session-abc",
        ),
        transport=httpx.MockTransport(handler),
    )
    client.complete_json("s", "u")
    client.complete_json("s", "u")

    assert seen == ["session-abc", "session-abc"]


def test_opencode_session_is_generated_and_stable():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("x-opencode-session"))
        return _completion_response()

    client = LLMClient(
        _settings(llm_base_url="https://opencode.ai/zen/v1"),
        transport=httpx.MockTransport(handler),
    )
    client.complete_json("s", "u")
    client.complete_json("s", "u")

    assert seen[0]
    assert seen[0] == seen[1]
    assert len(seen[0]) >= 16


def test_unavailable_without_key():
    client = LLMClient(Settings(llm_api_key="", llm_model=""))

    with pytest.raises(LLMUnavailable):
        client.complete_json("s", "u")


def test_strip_code_fence():
    assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert strip_code_fence('{"a": 1}') == '{"a": 1}'


def test_parse_json_content():
    completion = LLMCompletion(content='```json\n{"a": 1}\n```')

    assert parse_json_content(completion) == {"a": 1}


@pytest.mark.parametrize(
    ("provider", "base_url"),
    [
        ("openai", "https://api.openai.com/v1"),
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai"),
        ("opencode", "https://opencode.ai/zen/go/v1"),
        ("openrouter", "https://openrouter.ai/api/v1"),
        ("groq", "https://api.groq.com/openai/v1"),
        ("mistral", "https://api.mistral.ai/v1"),
    ],
)
def test_provider_presets(provider, base_url):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return _completion_response()

    client = LLMClient(
        _settings(llm_provider=provider), transport=httpx.MockTransport(handler)
    )
    client.complete_json("s", "u")

    assert seen["url"].startswith(f"{base_url}/chat/completions")


def test_gemini_key_is_sent_as_bearer():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers.get("authorization")
        return _completion_response()

    client = LLMClient(
        _settings(llm_provider="gemini", llm_api_key="AIza-test-key"),
        transport=httpx.MockTransport(handler),
    )
    client.complete_json("s", "u")

    assert seen["authorization"] == "Bearer AIza-test-key"


def test_explicit_base_url_overrides_preset():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return _completion_response()

    client = LLMClient(
        _settings(
            llm_provider="gemini",
            llm_base_url="https://my-gateway.example/v1",
        ),
        transport=httpx.MockTransport(handler),
    )
    client.complete_json("s", "u")

    assert seen["url"].startswith("https://my-gateway.example/v1/chat/completions")


def test_extra_headers_are_merged():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["api_key"] = request.headers.get("api-key")
        seen["authorization"] = request.headers.get("authorization")
        return _completion_response()

    client = LLMClient(
        _settings(llm_extra_headers='{"api-key": "azure-secret"}'),
        transport=httpx.MockTransport(handler),
    )
    client.complete_json("s", "u")

    assert seen["api_key"] == "azure-secret"
    assert seen["authorization"] == "Bearer test-key"


def test_query_parameters_are_appended():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return _completion_response()

    client = LLMClient(
        _settings(llm_query="api-version=2024-02-01"),
        transport=httpx.MockTransport(handler),
    )
    client.complete_json("s", "u")

    assert seen["url"].endswith("/chat/completions?api-version=2024-02-01")


def test_invalid_extra_headers_raise():
    client = LLMClient(
        _settings(llm_extra_headers="{not-json"),
        transport=httpx.MockTransport(lambda request: _completion_response()),
    )

    with pytest.raises(LLMError):
        client.complete_json("s", "u")


def test_opencode_provider_injects_session_header():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["session"] = request.headers.get("x-opencode-session")
        return _completion_response()

    client = LLMClient(
        _settings(llm_provider="opencode", llm_session_id="pinned-session"),
        transport=httpx.MockTransport(handler),
    )
    client.complete_json("s", "u")

    assert seen["session"] == "pinned-session"
