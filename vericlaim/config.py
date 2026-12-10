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
CONTRACT_TEXT_PATH = DATA_DIR / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"


DEFAULT_OCR_LANG = "fra+eng"  # the synthetic estimates are in French
DEFAULT_OCR_MIN_CHARS = 20  # a PDF page with less digital text than this is treated as scanned
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"  # dense clause retrieval (Task 05)
EMBEDDING_DISABLED_VALUES = {"none", "off", "false", "0", "bm25"}
DEFAULT_VISION_TIMEOUT_S = 30.0  # seconds for one OpenAI-compatible vision request


@dataclass(frozen=True)
class Settings:
    llm_api_key: str | None
    llm_model: str | None
    runs_dir: Path
    tesseract_cmd: str | None = None  # path to the Tesseract executable; None = look it up on PATH
    ocr_lang: str = DEFAULT_OCR_LANG
    ocr_min_chars: int = DEFAULT_OCR_MIN_CHARS
    embedding_model: str | None = DEFAULT_EMBEDDING_MODEL  # None = keyword (BM25) retrieval only
    vision_model: str | None = None  # None = raster photos are skipped for human review
    llm_base_url: str | None = None  # OpenAI-compatible endpoint, e.g. a local Ollama server
    vision_timeout_s: float = DEFAULT_VISION_TIMEOUT_S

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
    try:
        ocr_min_chars = max(0, int(os.getenv("VERICLAIM_OCR_MIN_CHARS") or DEFAULT_OCR_MIN_CHARS))
    except ValueError:
        ocr_min_chars = DEFAULT_OCR_MIN_CHARS
    embedding_model = (os.getenv("VERICLAIM_EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL).strip()
    if embedding_model.lower() in EMBEDDING_DISABLED_VALUES:
        embedding_model = None
    try:
        vision_timeout_s = float(os.getenv("VERICLAIM_VISION_TIMEOUT_S") or DEFAULT_VISION_TIMEOUT_S)
    except ValueError:
        vision_timeout_s = DEFAULT_VISION_TIMEOUT_S
    if not 0 < vision_timeout_s < float("inf"):
        vision_timeout_s = DEFAULT_VISION_TIMEOUT_S
    return Settings(
        llm_api_key=os.getenv("LLM_API_KEY") or None,
        llm_model=os.getenv("LLM_MODEL") or None,
        runs_dir=runs_dir,
        tesseract_cmd=os.getenv("TESSERACT_CMD") or None,
        ocr_lang=os.getenv("VERICLAIM_OCR_LANG") or DEFAULT_OCR_LANG,
        ocr_min_chars=ocr_min_chars,
        embedding_model=embedding_model,
        vision_model=(os.getenv("VERICLAIM_VISION_MODEL") or "").strip() or None,
        llm_base_url=(os.getenv("LLM_BASE_URL") or "").strip() or None,
        vision_timeout_s=vision_timeout_s,
    )
