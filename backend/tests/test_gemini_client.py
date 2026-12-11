from copy import deepcopy
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from google.genai import errors
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.clients.gemini import (
    MAX_REQUEST_ATTACHMENT_BYTES,
    GeminiAttachment,
    GeminiClient,
    GeminiClientError,
    _gemini_response_schema,
)
from app.core.config import Settings


class SampleResult(BaseModel):
    label: str = Field(pattern=r"^[a-z]+$")
    count: int


class StrictSampleResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str


class StrictNestedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str


class StrictNestedResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: StrictNestedItem
    items: list[StrictNestedItem]


class StubAPIError(errors.APIError):
    def __init__(self, code: int, message: str) -> None:
        Exception.__init__(self, message)
        self.code = code
        self.message = message


class FakeModels:
    def __init__(self, *outcomes: Any) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeSDKClient:
    def __init__(self, *outcomes: Any) -> None:
        self.models = FakeModels(*outcomes)
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "gemini_api_key": SecretStr("test-api-key"),
        "gemini_model": "gemini-test-model",
        "gemini_timeout_seconds": 12.5,
        "gemini_max_retries": 1,
    }
    values.update(overrides)
    return Settings(**values)


def _response(text: str | None, *, finish_reason: Any = None, block_reason: Any = None) -> Any:
    candidates = [] if finish_reason is None else [SimpleNamespace(finish_reason=finish_reason)]
    prompt_feedback = None if block_reason is None else SimpleNamespace(block_reason=block_reason)
    return SimpleNamespace(text=text, candidates=candidates, prompt_feedback=prompt_feedback)


def _client(*outcomes: Any, sleep_calls: list[float] | None = None) -> tuple[GeminiClient, FakeSDKClient]:
    sdk = FakeSDKClient(*outcomes)
    client = GeminiClient(
        _settings(),
        sdk_client=sdk,
        sleep=(sleep_calls if sleep_calls is not None else []).append,
    )
    return client, sdk


def test_import_and_backend_settings_do_not_require_gemini_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.gemini_api_key is None
    assert settings.gemini_model is None


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"gemini_api_key": None}, "API key"),
        ({"gemini_api_key": SecretStr("")}, "API key"),
        ({"gemini_model": None}, "model"),
        ({"gemini_model": "  "}, "model"),
    ],
)
def test_missing_gemini_configuration_fails_only_when_client_is_initialized(
    overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(GeminiClientError, match=message) as error:
        GeminiClient(_settings(**overrides), sdk_client=FakeSDKClient())
    assert error.value.code == "configuration_error"


@pytest.mark.parametrize(
    "overrides",
    [
        {"gemini_timeout_seconds": 0},
        {"gemini_timeout_seconds": -1},
        {"gemini_timeout_seconds": 120.1},
        {"gemini_max_retries": -1},
        {"gemini_max_retries": 2},
    ],
)
def test_rejects_invalid_gemini_timeout_and_retry_settings(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _settings(**overrides)


def test_secret_is_redacted_in_settings_representation_and_errors() -> None:
    settings = _settings()
    assert "test-api-key" not in repr(settings)
    with pytest.raises(GeminiClientError) as error:
        GeminiClient(_settings(gemini_api_key=SecretStr("")), sdk_client=FakeSDKClient())
    assert "test-api-key" not in str(error.value)


def test_configures_model_timeout_in_milliseconds_and_disables_sdk_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_factory(**kwargs: Any) -> FakeSDKClient:
        captured.update(kwargs)
        return FakeSDKClient(_response('{"label":"ok","count":1}'))

    monkeypatch.setattr("app.clients.gemini.genai.Client", fake_factory)
    client = GeminiClient(_settings())
    assert captured["api_key"] == "test-api-key"
    assert captured["http_options"].timeout == 12_500
    assert captured["http_options"].retry_options.attempts == 1
    assert captured["http_options"].retry_options.http_status_codes == []
    result = client.generate_structured("Return a test result", SampleResult)
    assert result == SampleResult(label="ok", count=1)
    assert captured["api_key"] not in repr(client._settings)
    client.close()


def test_text_only_request_uses_configured_model_and_caller_schema() -> None:
    client, sdk = _client(_response('{"label":"claim","count":2}'))
    result = client.generate_structured("Extract a count", SampleResult)
    call = sdk.models.calls[0]
    assert result == SampleResult(label="claim", count=2)
    assert call["model"] == "gemini-test-model"
    assert call["contents"] == ["Extract a count"]
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_schema is not SampleResult


def test_structured_request_returns_provider_usage_when_sdk_reports_it() -> None:
    response = _response('{"label":"claim","count":2}')
    response.usage_metadata = SimpleNamespace(
        prompt_token_count=321,
        candidates_token_count=45,
        thoughts_token_count=12,
    )
    client, _sdk = _client(response)

    result, usage = client.generate_structured_with_usage("Extract a count", SampleResult)

    assert result == SampleResult(label="claim", count=2)
    assert usage == {"input_tokens": 321, "output_tokens": 45, "thinking_tokens": 12}


def test_structured_request_reports_unavailable_usage_as_none() -> None:
    client, _sdk = _client(_response('{"label":"claim","count":2}'))
    _result, usage = client.generate_structured_with_usage("Extract a count", SampleResult)
    assert usage is None


def test_gemini_schema_omits_unsupported_additional_properties_but_pydantic_stays_strict() -> None:
    client, sdk = _client(_response('{"label":"ok","unexpected":true}'))

    with pytest.raises(GeminiClientError) as error:
        client.generate_structured("Return a strict result", StrictSampleResult)

    assert error.value.code == "invalid_output"
    schema = sdk.models.calls[0]["config"].response_schema

    def contains_additional_properties(value: Any) -> bool:
        if isinstance(value, dict):
            return any(
                key in {"additionalProperties", "additional_properties"}
                or contains_additional_properties(item)
                for key, item in value.items()
            )
        if isinstance(value, list):
            return any(contains_additional_properties(item) for item in value)
        return False

    assert isinstance(schema, dict)
    assert not contains_additional_properties(schema)


def test_nested_schema_adaptation_is_recursive_non_mutating_and_keeps_nested_validation() -> None:
    original_schema = StrictNestedResult.model_json_schema()
    original_schema_snapshot = deepcopy(original_schema)
    adapted_schema = _gemini_response_schema(StrictNestedResult)

    def contains_additional_properties(value: Any) -> bool:
        if isinstance(value, dict):
            return any(
                key in {"additionalProperties", "additional_properties"}
                or contains_additional_properties(item)
                for key, item in value.items()
            )
        if isinstance(value, list):
            return any(contains_additional_properties(item) for item in value)
        return False

    assert original_schema == original_schema_snapshot
    assert contains_additional_properties(original_schema)
    assert not contains_additional_properties(adapted_schema)

    client, _sdk = _client(_response('{"item":{"label":"ok","extra":1},"items":[]}'))
    with pytest.raises(GeminiClientError) as error:
        client.generate_structured("Return a nested strict result", StrictNestedResult)
    assert error.value.code == "invalid_output"


def test_optional_text_and_all_supported_binary_mime_types_are_forwarded() -> None:
    attachments = [
        GeminiAttachment(b"jpeg", "image/jpeg"),
        GeminiAttachment(b"png", "image/png"),
        GeminiAttachment(b"%PDF-1.7", "application/pdf"),
    ]
    client, sdk = _client(_response('{"label":"ok","count":3}'))
    client.generate_structured(
        "Analyze the supplied content",
        SampleResult,
        attachments=attachments,
        text_content=["Decoded TXT document"],
    )
    contents = sdk.models.calls[0]["contents"]
    assert contents[:2] == ["Analyze the supplied content", "Decoded TXT document"]
    parts = contents[2:]
    assert [part.inline_data.mime_type for part in parts] == [
        "image/jpeg",
        "image/png",
        "application/pdf",
    ]
    assert [part.inline_data.data for part in parts] == [b"jpeg", b"png", b"%PDF-1.7"]


@pytest.mark.parametrize(
    ("prompt", "attachments", "text_content"),
    [
        ("  ", (), ()),
        ("prompt", (GeminiAttachment(b"", "image/png"),), ()),
        ("prompt", (GeminiAttachment(b"x", "image/svg+xml"),), ()),
        ("prompt", (GeminiAttachment("not bytes", "image/jpeg"),), ()),
        ("prompt", (GeminiAttachment(b"x", "image/jpeg; charset=utf8"),), ()),
        ("prompt", (), ("  ",)),
    ],
)
def test_invalid_request_content_is_rejected_before_provider_call(
    prompt: str, attachments: tuple[GeminiAttachment, ...], text_content: tuple[str, ...]
) -> None:
    client, sdk = _client(_response('{"label":"unused","count":1}'))
    with pytest.raises(GeminiClientError) as error:
        client.generate_structured(prompt, SampleResult, attachments=attachments, text_content=text_content)
    assert error.value.code == "invalid_input"
    assert sdk.models.calls == []


def test_oversized_combined_attachments_are_rejected_without_truncation() -> None:
    attachment = GeminiAttachment(b"x" * (MAX_REQUEST_ATTACHMENT_BYTES + 1), "application/pdf")
    client, sdk = _client(_response('{"label":"unused","count":1}'))
    with pytest.raises(GeminiClientError, match="exceeds") as error:
        client.generate_structured("Inspect this", SampleResult, attachments=[attachment])
    assert error.value.code == "invalid_input"
    assert sdk.models.calls == []


def test_rejects_non_pydantic_response_model_before_provider_call() -> None:
    client, sdk = _client(_response("{}"))
    with pytest.raises(GeminiClientError) as error:
        client.generate_structured("prompt", dict)  # type: ignore[arg-type]
    assert error.value.code == "invalid_input"
    assert sdk.models.calls == []


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (_response(None), "empty_response"),
        (_response(""), "empty_response"),
        (_response("not-json"), "invalid_output"),
        (_response('{"label":"ok"}'), "invalid_output"),
        (_response('{"label":12,"count":"wrong"}'), "invalid_output"),
        (_response('{"label":"UPPER","count":1}'), "invalid_output"),
        (_response('{"label":"ok","count":1}', finish_reason="MAX_TOKENS"), "truncated_response"),
        (_response(None, finish_reason="SAFETY"), "blocked_response"),
        (_response(None, block_reason="SAFETY"), "blocked_response"),
    ],
)
def test_invalid_empty_blocked_and_truncated_responses_are_explicit(
    response: Any, code: str
) -> None:
    client, _sdk = _client(response)
    with pytest.raises(GeminiClientError) as error:
        client.generate_structured("prompt", SampleResult)
    assert error.value.code == code


def test_retries_temporary_rate_limit_once_then_succeeds() -> None:
    waits: list[float] = []
    client, sdk = _client(
        StubAPIError(429, "rate limit"),
        _response('{"label":"ok","count":1}'),
        sleep_calls=waits,
    )
    assert client.generate_structured("prompt", SampleResult).label == "ok"
    assert len(sdk.models.calls) == 2
    assert waits == [0.25]


def test_does_not_retry_permanent_quota_auth_or_invalid_request_failures() -> None:
    for failure, expected_code in [
        (StubAPIError(429, "quota exhausted"), "quota_exhausted"),
        (StubAPIError(401, "sensitive key diagnostic"), "authentication_failed"),
        (StubAPIError(400, "invalid request"), "invalid_input"),
        (StubAPIError(404, "unknown model"), "configuration_error"),
    ]:
        client, sdk = _client(failure, _response('{"label":"never","count":0}'))
        with pytest.raises(GeminiClientError) as error:
            client.generate_structured("prompt", SampleResult)
        assert error.value.code == expected_code
        assert len(sdk.models.calls) == 1
        assert "sensitive key diagnostic" not in str(error.value)


def test_retries_timeout_and_transient_server_failure_with_bounded_attempts() -> None:
    for failure, expected_code in [
        (httpx.ReadTimeout("timeout"), "timeout"),
        (StubAPIError(503, "server failure"), "provider_unavailable"),
        (httpx.ConnectError("offline"), "provider_unavailable"),
    ]:
        waits: list[float] = []
        client, sdk = _client(failure, failure, sleep_calls=waits)
        with pytest.raises(GeminiClientError) as error:
            client.generate_structured("prompt", SampleResult)
        assert error.value.code == expected_code
        assert len(sdk.models.calls) == 2
        assert waits == [0.25]


def test_zero_retry_setting_means_exactly_one_provider_attempt() -> None:
    sdk = FakeSDKClient(httpx.ConnectError("offline"), _response('{"label":"ok","count":1}'))
    client = GeminiClient(_settings(gemini_max_retries=0), sdk_client=sdk, sleep=lambda _: None)
    with pytest.raises(GeminiClientError) as error:
        client.generate_structured("prompt", SampleResult)
    assert error.value.code == "provider_unavailable"
    assert len(sdk.models.calls) == 1


