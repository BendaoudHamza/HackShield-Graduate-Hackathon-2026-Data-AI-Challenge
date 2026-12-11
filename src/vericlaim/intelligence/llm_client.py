"""Single Ollama client used by VeriClaim agents.

All inference stays on the machine running the Ollama server when OLLAMA_HOST
points to a local server (default: http://localhost:11434).
"""
from __future__ import annotations

import os
from typing import Any

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # environment variables can also be set by the shell
    pass


def get_llm_client():
    """Return an Ollama Python client; fail clearly if Ollama is unavailable."""
    try:
        from ollama import Client
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("Missing dependency. Install with: pip install ollama") from exc

    host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180"))
    return Client(host=host, timeout=timeout)


def get_model_name() -> str:
    # Set this to the exact model tag shown by `ollama list`.
    return os.getenv("VERICLAIM_MODEL", "llama3.2:3b")


def generate_json(messages: list[dict[str, str]], schema: dict[str, Any]) -> str:
    """Generate JSON constrained by a JSON Schema using Ollama structured output."""
    client = get_llm_client()
    response = client.chat(
        model=get_model_name(),
        messages=messages,
        format=schema,
        stream=False,
        options={
            "temperature": float(os.getenv("VERICLAIM_TEMPERATURE", "0")),
            "num_ctx": int(os.getenv("OLLAMA_NUM_CTX", "8192")),
        },
        keep_alive=os.getenv("OLLAMA_KEEP_ALIVE", "10m"),
    )
    content = response.message.content
    if not content:
        raise RuntimeError("Ollama returned an empty response")
    return content


def check_ollama() -> dict[str, Any]:
    """Check local server connectivity and whether the configured model exists."""
    client = get_llm_client()
    models = client.list().models
    names = [getattr(model, "model", None) or getattr(model, "name", "") for model in models]
    configured = get_model_name()
    return {
        "host": os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        "configured_model": configured,
        "model_available": configured in names,
        "available_models": names,
    }
