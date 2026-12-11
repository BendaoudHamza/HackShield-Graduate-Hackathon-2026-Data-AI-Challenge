import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Sequence, TypeVar

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings

T = TypeVar("T", bound=BaseModel)

MAX_REQUEST_ATTACHMENT_BYTES = 20 * 1024 * 1024
RETRY_BACKOFF_SECONDS = 0.25
_SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "application/pdf"}
_TRANSIENT_STATUS_CODES = {408, 429, 500, 502, 503, 504, 529}


class GeminiClientError(RuntimeError):
    """Safe, caller-facing Gemini client failure with a stable code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class GeminiAttachment:
    """Prepared binary content for one supported Gemini modality."""

    data: bytes
    mime_type: str


class GeminiClient:
    """Reusable synchronous Gemini client for caller-defined structured output."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        sdk_client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings or get_settings()
        api_key = self._settings.gemini_api_key
        model = self._settings.gemini_model
        if api_key is None or not api_key.get_secret_value().strip():
            raise GeminiClientError("configuration_error", "Gemini API key is not configured.")
        if model is None or not model.strip():
            raise GeminiClientError("configuration_error", "Gemini model is not configured.")
        self._model = model.strip()
        self._max_retries = self._settings.gemini_max_retries
        self._sleep = sleep

        # The SDK gets one transport attempt. Bounded retries are managed below
        # so the total request count is explicit and testable.
        http_options = types.HttpOptions(
            timeout=round(self._settings.gemini_timeout_seconds * 1000),
            retry_options=types.HttpRetryOptions(attempts=1, http_status_codes=[]),
        )
        self._client = (
            sdk_client
            if sdk_client is not None
            else genai.Client(
                api_key=api_key.get_secret_value(),
                http_options=http_options,
            )
        )

    def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        *,
        attachments: Sequence[GeminiAttachment] = (),
        text_content: Sequence[str] = (),
    ) -> T:
        """Send explicit text and optional image/PDF bytes; validate JSON output."""
        result, _usage = self.generate_structured_with_usage(
            prompt,
            response_model,
            attachments=attachments,
            text_content=text_content,
        )
        return result

    def generate_structured_with_usage(
        self,
        prompt: str,
        response_model: type[T],
        *,
        attachments: Sequence[GeminiAttachment] = (),
        text_content: Sequence[str] = (),
    ) -> tuple[T, dict[str, int | None] | None]:
        """Validate structured output and return SDK usage metadata when present."""
        contents = self._build_contents(prompt, attachments, text_content)
        if not isinstance(response_model, type) or not issubclass(response_model, BaseModel):
            raise GeminiClientError("invalid_input", "response_model must be a Pydantic model class.")

        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_gemini_response_schema(response_model),
        )
        response = self._generate_with_retry(contents, config)
        self._check_response_status(response)
        response_text = getattr(response, "text", None)
        if not isinstance(response_text, str) or not response_text.strip():
            raise GeminiClientError("empty_response", "Gemini returned no usable text content.")

        try:
            payload = json.loads(response_text)
            validated = response_model.model_validate(payload)
        except (json.JSONDecodeError, ValidationError, ValueError):
            raise GeminiClientError(
                "invalid_output",
                "Gemini returned structured content that does not match the requested model.",
            ) from None
        return validated, _usage_metadata(response)

    def close(self) -> None:
        """Release the SDK client's HTTP resources when the caller is finished."""
        close = getattr(self._client, "close", None)
        if callable(close):
            close()

    def _build_contents(
        self,
        prompt: str,
        attachments: Sequence[GeminiAttachment],
        text_content: Sequence[str],
    ) -> list[Any]:
        if not isinstance(prompt, str) or not prompt.strip():
            raise GeminiClientError("invalid_input", "Prompt must be a non-empty string.")
        if isinstance(attachments, (str, bytes)) or not isinstance(attachments, Sequence):
            raise GeminiClientError("invalid_input", "Attachments must be a sequence of GeminiAttachment values.")
        if isinstance(text_content, (str, bytes)) or not isinstance(text_content, Sequence):
            raise GeminiClientError("invalid_input", "text_content must be a sequence of strings.")

        contents: list[Any] = [prompt]
        for text in text_content:
            if not isinstance(text, str) or not text.strip():
                raise GeminiClientError("invalid_input", "Additional text content must be non-empty strings.")
            contents.append(text)

        total_bytes = 0
        for attachment in attachments:
            if not isinstance(attachment, GeminiAttachment):
                raise GeminiClientError("invalid_input", "Attachments must be GeminiAttachment values.")
            if attachment.mime_type not in _SUPPORTED_MIME_TYPES:
                raise GeminiClientError("invalid_input", "Attachment MIME type is not supported.")
            if not isinstance(attachment.data, bytes) or not attachment.data:
                raise GeminiClientError("invalid_input", "Attachment data must be non-empty bytes.")
            total_bytes += len(attachment.data)
            if total_bytes > MAX_REQUEST_ATTACHMENT_BYTES:
                raise GeminiClientError(
                    "invalid_input",
                    f"Combined attachment data exceeds the {MAX_REQUEST_ATTACHMENT_BYTES}-byte request limit.",
                )
            contents.append(types.Part.from_bytes(data=attachment.data, mime_type=attachment.mime_type))
        return contents

    def _generate_with_retry(self, contents: list[Any], config: types.GenerateContentConfig) -> Any:
        attempts = self._max_retries + 1
        for attempt in range(attempts):
            try:
                return self._client.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                )
            except (errors.APIError, httpx.TimeoutException, httpx.TransportError) as exc:
                mapped, retryable = self._map_provider_error(exc)
                if retryable and attempt + 1 < attempts:
                    self._sleep(RETRY_BACKOFF_SECONDS)
                    continue
                raise mapped from None
        raise GeminiClientError("provider_error", "Gemini request failed.")

    @staticmethod
    def _map_provider_error(
        exc: errors.APIError | httpx.TimeoutException | httpx.TransportError,
    ) -> tuple[GeminiClientError, bool]:
        if isinstance(exc, httpx.TimeoutException):
            return GeminiClientError("timeout", "Gemini request timed out."), True
        if isinstance(exc, httpx.TransportError):
            return GeminiClientError("provider_unavailable", "Gemini service is temporarily unavailable."), True

        status_code = getattr(exc, "code", None)
        provider_message = str(getattr(exc, "message", "")).lower()
        if status_code in {401, 403}:
            return GeminiClientError("authentication_failed", "Gemini authentication failed."), False
        if status_code == 404:
            return GeminiClientError("configuration_error", "Configured Gemini model is not available."), False
        if status_code == 429 and "quota" in provider_message:
            return GeminiClientError("quota_exhausted", "Gemini quota is exhausted."), False
        if status_code == 429:
            return GeminiClientError("rate_limited", "Gemini request was rate limited."), True
        if status_code in _TRANSIENT_STATUS_CODES:
            return GeminiClientError("provider_unavailable", "Gemini service is temporarily unavailable."), True
        if status_code == 400:
            return GeminiClientError("invalid_input", "Gemini rejected the request input."), False
        return GeminiClientError("provider_error", "Gemini rejected the request."), False

    @staticmethod
    def _check_response_status(response: Any) -> None:
        prompt_feedback = getattr(response, "prompt_feedback", None)
        block_reason = getattr(prompt_feedback, "block_reason", None)
        if _enum_name(block_reason) not in {"", "BLOCK_REASON_UNSPECIFIED", "UNSPECIFIED"}:
            raise GeminiClientError("blocked_response", "Gemini blocked the request or response.")

        for candidate in getattr(response, "candidates", None) or ():
            finish_reason = _enum_name(getattr(candidate, "finish_reason", None))
            if any(token in finish_reason for token in ("SAFETY", "BLOCK", "PROHIBITED", "RECITATION")):
                raise GeminiClientError("blocked_response", "Gemini blocked the request or response.")
            if finish_reason in {"MAX_TOKENS", "MAX_OUTPUT_TOKENS", "LENGTH"}:
                raise GeminiClientError("truncated_response", "Gemini response was truncated.")


def _enum_name(value: Any) -> str:
    if value is None:
        return ""
    return str(getattr(value, "name", value)).rsplit(".", 1)[-1].upper()


def _usage_metadata(response: Any) -> dict[str, int | None] | None:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    source_names = {
        "input_tokens": "prompt_token_count",
        "output_tokens": "candidates_token_count",
        "thinking_tokens": "thoughts_token_count",
    }
    values: dict[str, int | None] = {}
    for field, source in source_names.items():
        value = getattr(usage, source, None)
        values[field] = value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
    return values if any(value is not None for value in values.values()) else None


def _gemini_response_schema(response_model: type[BaseModel]) -> dict[str, Any]:
    """Build a Gemini-compatible schema while retaining Pydantic validation.

    Gemini's response schema does not accept JSON Schema's
    ``additionalProperties`` keyword. Runtime ``model_validate`` below still
    enforces the caller model's extra-field policy on the returned JSON.
    """

    def omit_unsupported(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: omit_unsupported(item)
                for key, item in value.items()
                if key != "additionalProperties"
            }
        if isinstance(value, list):
            return [omit_unsupported(item) for item in value]
        return value

    return omit_unsupported(response_model.model_json_schema())
