"""Phase 1 tests for FreeLLMAPI gateway configuration, LiteLLM routing, and probe."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from vericlaim.config import Settings
from vericlaim.llm import (
    LiteLLMClient,
    LLMUnavailableError,
    probe_freellmapi,
    resolve_litellm_model,
)


class _DummySchema(BaseModel):
    zone: str
    severity: str


def test_settings_enables_online_llm_when_api_base_set() -> None:
    cfg = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1/",
        LLM_MODEL="auto:smart",
        VERICLAIM_OFFLINE_MODE=False,
    )
    assert cfg.effective_api_base == "http://127.0.0.1:3001/v1"
    assert cfg.is_freellmapi_gateway is True
    assert cfg.use_online_llm is True
    assert resolve_litellm_model("auto:smart", cfg.effective_api_base) == "openai/auto:smart"
    assert resolve_litellm_model("gemini/gemini-2.5-flash", None) == "gemini/gemini-2.5-flash"


@pytest.mark.asyncio
async def test_litellm_client_3tier_json_cascade_and_routed_via(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1",
        LLM_API_KEY="freellmapi-test-key",
        LLM_MODEL="auto",
        VERICLAIM_OFFLINE_MODE=False,
    )
    calls: list[dict[str, Any]] = []

    async def fake_acompletion(**kwargs: Any) -> Any:
        calls.append(kwargs)
        # Fail Tier 1 (strict schema) and Tier 2 (json_object) to exercise Tier 3 rescue
        if kwargs.get("response_format") is not None:
            raise RuntimeError("response_format unsupported by upstream")
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content='```json\n{"zone": "portiere", "severity": "moderate"}\n```'
                    )
                )
            ],
            usage=SimpleNamespace(prompt_tokens=42, completion_tokens=15),
            _hidden_params={"additional_headers": {"X-Routed-Via": "groq/llama-4-scout"}},
        )

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    client = LiteLLMClient(cfg)
    parsed, stats = await client.complete_structured(
        system_prompt="Extract damage",
        user_prompt="Analyze",
        response_model=_DummySchema,
    )

    assert len(calls) == 3
    assert calls[0]["model"] == "openai/auto"
    assert calls[0]["api_base"] == "http://127.0.0.1:3001/v1"
    assert parsed.zone == "portiere"
    assert stats.routed_via == "groq/llama-4-scout"
    assert stats.prompt_tokens == 42


@pytest.mark.asyncio
async def test_litellm_client_raises_unavailable_when_gateway_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1",
        LLM_MODEL="auto",
        VERICLAIM_OFFLINE_MODE=False,
    )

    async def failing_acompletion(**kwargs: Any) -> Any:
        raise ConnectionError("Connection refused")

    monkeypatch.setattr("litellm.acompletion", failing_acompletion)
    client = LiteLLMClient(cfg)
    with pytest.raises(LLMUnavailableError):
        await client.complete_structured(
            system_prompt="sys",
            user_prompt="user",
            response_model=_DummySchema,
        )


@pytest.mark.asyncio
async def test_probe_freellmapi_parses_readyz_and_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/livez":
            return httpx.Response(200, json={"status": "ok", "version": "0.2.1"})
        if request.url.path == "/readyz":
            return httpx.Response(200, json={"status": "ok", "ready_upstreams": 3})
        if request.url.path == "/v1/models":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "gemini-2.5-flash", "supports_vision": True},
                        {"id": "llama-3.3-70b-versatile", "supports_vision": False},
                    ]
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        status_res = await probe_freellmapi(
            "http://127.0.0.1:3001/v1",
            api_key="freellmapi-test",
            client=http_client,
        )

    assert status_res.reachable is True
    assert status_res.ready is True
    assert status_res.ready_upstreams == 3
    assert "gemini-2.5-flash" in status_res.vision_models
    assert len(status_res.ready_models) == 2
