"""Client LLM unique (API compatible OpenAI, Groq par defaut).

La cle vient de l'environnement (GROQ_API_KEY), jamais du code ni du depot.
Les appels, jetons et erreurs sont comptes : un repli silencieux doit rester visible.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Callable, Optional

LLM = Callable[[str], str]  # prompt -> texte (JSON)
BASE_URL = "https://api.groq.com/openai/v1"
TEXT_MODEL = "openai/gpt-oss-120b"
VISION_MODEL = "qwen/qwen3.8-27b"

STATS = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
ERRORS: list[str] = []


def api_key() -> Optional[str]:
    return os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY")


def chat(model: str, content, **extra) -> str:
    base = (os.getenv("LLM_BASE_URL") or BASE_URL).rstrip("/")
    body = {"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0,
            "response_format": {"type": "json_object"}, **extra}
    req = urllib.request.Request(
        f"{base}/chat/completions", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json",
                 "User-Agent": "vericlaim/0.1"},  # l'agent par defaut d'urllib est souvent bloque
    )
    STATS["calls"] += 1
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        ERRORS.append(f"{model}: HTTP {exc.code} {exc.read().decode(errors='replace')[:300]}")
        raise
    except Exception as exc:
        ERRORS.append(f"{model}: {type(exc).__name__}: {exc}")
        raise
    usage = data.get("usage") or {}
    for k in ("prompt_tokens", "completion_tokens"):
        STATS[k] += usage.get(k, 0)
    return data["choices"][0]["message"]["content"]


def parse_json(raw: str) -> dict:
    data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()))
    if not isinstance(data, dict):
        raise ValueError("objet JSON attendu")
    return data


def text_from_env() -> Optional[LLM]:
    if not api_key():
        return None
    model = os.getenv("LLM_TEXT_MODEL") or TEXT_MODEL
    return lambda prompt: chat(model, prompt)


def vision_from_env() -> Optional[Callable[[str, str], str]]:
    """(prompt, image en data URL) -> texte JSON."""
    if not api_key():
        return None
    model = os.getenv("LLM_VISION_MODEL") or VISION_MODEL
    # reasoning_effort="none" : mode sans reflexion de qwen
    return lambda prompt, url: chat(
        model, [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": url}}],
        reasoning_effort="none",
    )
