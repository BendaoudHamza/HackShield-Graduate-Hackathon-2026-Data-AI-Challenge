"""Tests for the language-model client headers and parsing."""

import httpx
import pytest

from vericlaim.config import Settings
from vericlaim.llm import (
    LLMClient,
    LLMCompletion,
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
