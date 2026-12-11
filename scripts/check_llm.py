"""Probe the configured language-model provider with one trivial request.

Prints the reachability result and token usage; never prints the API key.
Usage: ``python scripts/check_llm.py``.
"""

from __future__ import annotations

from vericlaim.config import load_settings
from vericlaim.llm import LLMClient, LLMError, LLMUnavailable


def main() -> int:
    settings = load_settings()
    if not settings.llm_enabled:
        print("No provider configured: set LLM_API_KEY and LLM_MODEL in .env.")
        return 2

    client = LLMClient(settings)
    try:
        completion = client.complete_json(
            "You reply with a single JSON object.",
            'Reply exactly with {"ok": true}.',
        )
    except LLMUnavailable as exc:
        print(f"provider unavailable: {exc}")
        return 2
    except LLMError as exc:
        print(f"provider error: {exc}")
        return 1

    preview = completion.content.strip().replace("\n", " ")[:120]
    print("provider reachable")
    print(f"tokens: prompt={completion.prompt_tokens} completion={completion.completion_tokens}")
    print(f"content preview: {preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
