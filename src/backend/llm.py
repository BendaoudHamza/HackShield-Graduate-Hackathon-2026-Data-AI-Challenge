"""The only module allowed to call a language model (later).

Owner: Aymane. Signatures are fixed by docs/CONTRACT.md.
"""

from __future__ import annotations


def complete(prompt: str) -> str:
    """Not used by the baseline."""
    raise NotImplementedError
