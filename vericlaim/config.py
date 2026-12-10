"""Project paths and environment settings.

Settings are read from environment variables, optionally loaded from a local
``.env`` file. No variable is required: without ``LLM_API_KEY`` the project runs
in offline mode, so importing the package and running the tests never needs a key.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACTS_DIR = REPO_ROOT / "contracts"
DATA_DIR = REPO_ROOT / "data"
EVIDENCE_STORE_SCHEMA_PATH = CONTRACTS_DIR / "evidence-store.schema.json"


@dataclass(frozen=True)
class Settings:
    llm_api_key: str | None
    llm_model: str | None
    runs_dir: Path

    @property
    def offline(self) -> bool:
        """True when no LLM key is configured; LLM-backed steps must be skipped."""
        return not self.llm_api_key


def get_settings() -> Settings:
    """Build settings from the environment. A local ``.env`` never overrides real env vars."""
    load_dotenv(REPO_ROOT / ".env", override=False)
    runs_dir = Path(os.getenv("VERICLAIM_RUNS_DIR") or REPO_ROOT / "runs")
    if not runs_dir.is_absolute():
        runs_dir = REPO_ROOT / runs_dir
    return Settings(
        llm_api_key=os.getenv("LLM_API_KEY") or None,
        llm_model=os.getenv("LLM_MODEL") or None,
        runs_dir=runs_dir,
    )
