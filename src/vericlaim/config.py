"""Configuration loader for VeriClaim (loads .env without committing secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    project_root: Path
    offline: bool = False

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key.strip())


def get_settings() -> Settings:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("LLM_API_KEY") or ""
    model = os.getenv("GEMINI_MODEL") or os.getenv("LLM_MODEL") or "gemini-3.5-flash-lite"
    return Settings(
        gemini_api_key=api_key.strip(),
        gemini_model=model.strip(),
        project_root=PROJECT_ROOT,
    )
