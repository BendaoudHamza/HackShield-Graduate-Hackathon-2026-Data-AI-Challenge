"""Shared helpers for LiteLLM analyzers."""


def response_text(response: object) -> str:
    """Return text from a LiteLLM completion or report an invalid response."""
    choices = getattr(response, "choices", None)
    if not choices:
        raise RuntimeError("The model returned no response choices.")

    content = getattr(choices[0].message, "content", None)
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("The model returned no text content.")

    return content
