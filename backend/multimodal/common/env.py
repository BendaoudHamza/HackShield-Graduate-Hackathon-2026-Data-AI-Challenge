"""Configuration lookup for the multimodal package.

The process environment wins; otherwise the value comes from the local,
git-ignored ``.env`` file at the repository root. The file is read once and
never injected into ``os.environ``: other packages sharing the process (the
core API, its tests) keep seeing only their own environment.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

_DOTENV = Path(__file__).resolve().parents[3] / ".env"


@lru_cache(maxsize=1)
def _dotenv() -> dict[str, str]:
    try:
        from dotenv import dotenv_values
    except Exception:  # pragma: no cover - python-dotenv is optional
        return {}
    if not _DOTENV.is_file():
        return {}
    return {key: value for key, value in dotenv_values(_DOTENV).items() if value is not None}


def getenv(name: str, default: str | None = None) -> str | None:
    """Return ``os.environ[name]`` if set (even empty), else the ``.env`` value, else ``default``."""
    if name in os.environ:
        return os.environ[name]
    return _dotenv().get(name, default)
