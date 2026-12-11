"""Centralized dynamic configuration for VeriClaim models, paths, and offline flags."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ENV_LOADED = False

# Canonical attachment extension sets shared across API, orchestrator, and agents.
RASTER_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
)
IMAGE_EXTENSIONS: frozenset[str] = RASTER_IMAGE_EXTENSIONS | {".svg"}
TEXT_DOC_EXTENSIONS: frozenset[str] = frozenset({".txt"})
PDF_DOC_EXTENSIONS: frozenset[str] = frozenset({".pdf"})
RASTER_DOC_EXTENSIONS: frozenset[str] = RASTER_IMAGE_EXTENSIONS | {".tif", ".tiff"}
DOCUMENT_EXTENSIONS: frozenset[str] = (
    TEXT_DOC_EXTENSIONS | PDF_DOC_EXTENSIONS | {".tif", ".tiff"}
)

_DEFAULT_BLUR_THRESHOLD = 50.0
_DEFAULT_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
_DEFAULT_MAX_UPLOAD_FILES = 20


def load_optional_env(env_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding existing environment variables."""
    global _ENV_LOADED
    if _ENV_LOADED and env_path is None:
        return
    target = env_path or (_REPO_ROOT / ".env")
    if target.is_file():
        load_dotenv(dotenv_path=target, override=False)
    if env_path is None:
        _ENV_LOADED = True


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    lowered = raw.strip().lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    return default


def _parse_int(raw: str | None, default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
        return val if val > 0 else default
    except ValueError:
        return default


def _parse_float(raw: str | None, default: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
        return val if val >= 0.0 else default
    except ValueError:
        return default


def get_ollama_base_url() -> str:
    load_optional_env()
    return (os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434").rstrip("/")


def get_ollama_llm_model() -> str:
    load_optional_env()
    return (
        os.getenv("OLLAMA_LLM_MODEL")
        or os.getenv("LLM_MODEL")
        or os.getenv("OLLAMA_MODEL")
        or "qwen3.5:2b"
    ).strip()


def get_ollama_embed_model() -> str:
    load_optional_env()
    return (
        os.getenv("OLLAMA_EMBED_MODEL")
        or os.getenv("EMBED_MODEL")
        or "embeddinggemma-2:270m"
    ).strip()


def get_ollama_think() -> bool:
    load_optional_env()
    return _parse_bool(os.getenv("OLLAMA_THINK"), default=False)


def get_ollama_num_predict() -> int:
    load_optional_env()
    return _parse_int(os.getenv("OLLAMA_NUM_PREDICT"), default=220)


def get_ollama_num_gpu() -> int | None:
    load_optional_env()
    raw = os.getenv("OLLAMA_NUM_GPU")
    if raw is None or not raw.strip():
        return None
    try:
        val = int(raw.strip())
        return val if val >= 0 else None
    except ValueError:
        return None


def get_blur_threshold() -> float:
    load_optional_env()
    return _parse_float(os.getenv("BLUR_THRESHOLD"), default=_DEFAULT_BLUR_THRESHOLD)


def get_max_upload_bytes() -> int:
    load_optional_env()
    return _parse_int(
        os.getenv("VERICLAIM_MAX_UPLOAD_BYTES"), default=_DEFAULT_MAX_UPLOAD_BYTES
    )


def get_max_upload_files() -> int:
    load_optional_env()
    return _parse_int(
        os.getenv("VERICLAIM_MAX_UPLOAD_FILES"), default=_DEFAULT_MAX_UPLOAD_FILES
    )


def get_uploads_dir() -> Path:
    load_optional_env()
    raw = (os.getenv("VERICLAIM_UPLOADS_DIR") or "results/uploads").strip()
    candidate = Path(raw)
    if not candidate.is_absolute():
        return (_REPO_ROOT / candidate).resolve()
    return candidate.resolve()


def get_yolo_model_path() -> Path:
    """Resolve the detector path relative to the repo root, independent of CWD."""
    load_optional_env()
    raw = (
        os.getenv("YOLO_MODEL_PATH")
        or os.getenv("YOLO_ONNX_PATH")
        or "models/vehide_yolov8n.onnx"
    ).strip()
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    return (_REPO_ROOT / candidate).resolve()


def get_vericlaim_db_path() -> Path:
    load_optional_env()
    raw = (os.getenv("VERICLAIM_DB_PATH") or "results/vericlaim.db").strip()
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        return (_REPO_ROOT / candidate).resolve()
    return candidate.resolve()


def is_offline_mode() -> bool:
    load_optional_env()
    return _parse_bool(os.getenv("VERICLAIM_OFFLINE"), default=False)
