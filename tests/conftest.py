import pytest


@pytest.fixture(autouse=True)
def _sans_vrai_llm(monkeypatch):
    """Les tests ne doivent jamais appeler une API payante, meme si une cle est definie."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
