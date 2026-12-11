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

    # Step 2, image agent. The values are explained in backend/README.md ("Step 2: image agent").
    damage_model_path: Path = _REPO_ROOT / "models" / "damage_best.pt"
    panel_model_path: Path = _REPO_ROOT / "models" / "parts_segmentation.pt"
    panel_min_share: float = 0.5  # a damage box is "on" a panel when the panel covers at least this share of it
    damage_conf_possible: float = 0.25  # a box under this score is ignored
    damage_conf_confirmed: float = 0.5  # from this score a box counts as damage, below it as "possible damage"
    clear_confidence: float = 0.5  # how much a "no damage visible" record is trusted
    svg_confidence: float = 0.5  # how much a record read from an SVG drawing's text is trusted
    phash_reused_max: int = 5  # pHash distance (bits out of 64) up to which a photo counts as reused
    phash_similar_max: int = 10  # up to this distance it is only "similar" (a note for the reviewer)

    # Document reading (step 2) with NuExtract3, served by Ollama.
    ollama_url: str = "http://localhost:11434"
    document_model: str = "numind/nuextract3:q4_k_m"
    document_dpi: int = 110  # PDF pages are turned into images at this resolution
    document_max_pages: int = 6  # longer documents: only the first pages are read
    document_timeout_s: float = 300
    document_context: int = 16384  # tokens; one page image is about 1,200 tokens at 110 dpi
    document_keep_alive: str = "5m"  # how long Ollama keeps the model in the graphics card after a call
    extract_on_submit: bool = True  # read the documents of a claim right after it is sent from the portal
    analyse_on_submit: bool = True  # also run the image agent then; the decision follows when either one ran
    warm_up_model: bool = True  # load the model when the API starts, so the first customer does not wait

    @property
    def dataset_dir(self) -> Path:
        """Folder of the synthetic dataset (policies.json and claims.json)."""
        return self.repo_root / "data" / "synthetic-dataset"

    @property
    def contract_path(self) -> Path:
        """The general conditions loaded as contract version 1."""
        return self.dataset_dir / "contracts" / "auto-policy-synthetic.md"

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
