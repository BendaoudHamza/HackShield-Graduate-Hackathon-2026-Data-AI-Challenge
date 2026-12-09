from google.genai.types import Model
import pytest

from claimshield import provider
from claimshield.models import ExtractionResult


def test_catalog_respects_capability_and_fallback_order():
    catalog = [Model(name="models/embed", supported_actions=["embedContent"]),
               Model(name="models/alternate", supported_actions=["generateContent"])]
    assert provider.select_model(catalog, ["embed", "models/alternate"]) == "alternate"
    with pytest.raises(RuntimeError, match="supports generation"):
        provider.select_model(catalog, ["absent", "embed"])


def test_unconfigured_provider(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        provider.verified_model()


def test_langchain_structured_binding(monkeypatch):
    monkeypatch.setattr(provider, "verified_model", lambda: "offline-model")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-fixture")
    chain = provider.structured_workflow(ExtractionResult)
    assert callable(chain.ainvoke)
