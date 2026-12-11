"""OPENAI_MODEL_AUDIO is canonical, OPENAI_TRANSCRIPTION_MODEL is a backward-compatible
alias, on both the multimodal side and the core provider settings. No network call."""
from __future__ import annotations

import logging

import pytest

from backend.multimodal.common import llm
from backend.providers.openai.config import OpenAISettings


@pytest.fixture(autouse=True)
def _reset_warning():
    llm._alias_conflict_reported = False
    yield
    llm._alias_conflict_reported = False


@pytest.mark.parametrize(
    ("canonical", "alias", "expected"),
    [
        ("", "", None),
        ("", "legacy-model", "legacy-model"),
        ("canonical-model", "", "canonical-model"),
        ("canonical-model", "legacy-model", "canonical-model"),
        ("  ", "legacy-model", "legacy-model"),
    ],
)
def test_audio_model_resolution(monkeypatch, canonical, alias, expected):
    monkeypatch.setenv("OPENAI_MODEL_AUDIO", canonical)
    monkeypatch.setenv("OPENAI_TRANSCRIPTION_MODEL", alias)
    assert llm.audio_model() == expected


def test_conflicting_values_warn_once(monkeypatch, caplog):
    monkeypatch.setenv("OPENAI_MODEL_AUDIO", "canonical-model")
    monkeypatch.setenv("OPENAI_TRANSCRIPTION_MODEL", "legacy-model")
    with caplog.at_level(logging.WARNING):
        llm.audio_model()
        llm.audio_model()
    assert sum("differ" in record.message for record in caplog.records) == 1


def test_alias_alone_enables_audio_only_with_key_and_ai_switch(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL_AUDIO", "")
    monkeypatch.setenv("OPENAI_TRANSCRIPTION_MODEL", "legacy-model")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("DEEPVISION_AI_ENABLED", "true")
    assert llm.llm_configured("AUDIO") is False  # no key: still disabled
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setenv("DEEPVISION_AI_ENABLED", "false")
    assert llm.llm_configured("AUDIO") is False  # AI switch off: still disabled
    monkeypatch.setenv("DEEPVISION_AI_ENABLED", "true")
    assert llm.llm_configured("AUDIO") is True
    monkeypatch.setenv("OPENAI_TRANSCRIPTION_MODEL", "")
    assert llm.llm_configured("AUDIO") is False  # no model at all: disabled


def test_capabilities_report_the_resolved_model_only_when_configured(monkeypatch):
    from backend.multimodal.router import capabilities

    monkeypatch.setenv("OPENAI_MODEL_AUDIO", "")
    monkeypatch.setenv("OPENAI_TRANSCRIPTION_MODEL", "legacy-model")
    monkeypatch.setenv("DEEPVISION_AI_ENABLED", "false")
    assert capabilities().openai_audio is False and capabilities().audio_model is None
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setenv("DEEPVISION_AI_ENABLED", "true")
    assert capabilities().openai_audio is True and capabilities().audio_model == "legacy-model"


def test_provider_settings_accept_both_names(monkeypatch):
    monkeypatch.delenv("OPENAI_MODEL_AUDIO", raising=False)
    monkeypatch.delenv("OPENAI_TRANSCRIPTION_MODEL", raising=False)
    assert OpenAISettings(_env_file=None).transcription_model == "gpt-transcribe"
    monkeypatch.setenv("OPENAI_TRANSCRIPTION_MODEL", "legacy-model")
    assert OpenAISettings(_env_file=None).transcription_model == "legacy-model"
    monkeypatch.setenv("OPENAI_MODEL_AUDIO", "canonical-model")
    assert OpenAISettings(_env_file=None).transcription_model == "canonical-model"
