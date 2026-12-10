"""Runtime settings, read from the environment (prefix VERICLAIM_) or backend/.env."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """All the settings of the backend. Each one can be changed with an environment variable named
    VERICLAIM_<NAME>, for example VERICLAIM_DATABASE_URL.
    """
    model_config = SettingsConfigDict(env_prefix="VERICLAIM_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim"
    repo_root: Path = _REPO_ROOT
    today: date | None = None  # fixes "today" for the future-date check in tests
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    max_file_bytes: int = 25 * 1024 * 1024

    @property
    def dataset_dir(self) -> Path:
        """Folder of the synthetic dataset (policies.json and claims.json)."""
        return self.repo_root / "data" / "synthetic-dataset"

    @property
    def uploads_dir(self) -> Path:
        """Folder where the files sent from the customer portal are saved (data/uploads)."""
        return self.repo_root / "data" / "uploads"

    def effective_today(self) -> date:
        """Today's date. The tests fix it with VERICLAIM_TODAY, so 'a date in the future' always means the same
        thing.
        """
        return self.today or date.today()


@lru_cache
def get_settings() -> Settings:
    """Return the settings. They are read once, then the same object is reused (lru_cache)."""
    return Settings()
