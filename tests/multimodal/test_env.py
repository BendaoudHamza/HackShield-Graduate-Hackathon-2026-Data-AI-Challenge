from __future__ import annotations

import os

from backend.multimodal.common import env


def _use_dotenv(monkeypatch, tmp_path, content: str) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(content, encoding="utf-8")
    monkeypatch.setattr(env, "_DOTENV", dotenv)
    env._dotenv.cache_clear()


def test_dotenv_is_read_without_touching_process_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("MM_TEST_ONLY_VAR", raising=False)
    _use_dotenv(monkeypatch, tmp_path, "MM_TEST_ONLY_VAR=from-file\n")
    try:
        assert env.getenv("MM_TEST_ONLY_VAR") == "from-file"
        assert "MM_TEST_ONLY_VAR" not in os.environ
    finally:
        env._dotenv.cache_clear()


def test_process_environment_wins_even_when_empty(monkeypatch, tmp_path):
    _use_dotenv(monkeypatch, tmp_path, "OPENAI_MODEL_VISION=model-from-file\n")
    try:
        monkeypatch.setenv("OPENAI_MODEL_VISION", "")
        assert env.getenv("OPENAI_MODEL_VISION") == ""
        assert env.getenv("MM_ABSENT_VAR", "default") == "default"
    finally:
        env._dotenv.cache_clear()
