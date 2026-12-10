"""Configuration settings for the VeriClaim pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _load_dotenv_if_present(env_path: Path) -> None:
    """Load simple KEY=VALUE entries from a local .env file without overwriting OS env."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration for VeriClaim."""

    repo_root: Path = field(default_factory=_repo_root)
    llm_mode: str = "local"  # "local" (deterministic) or "ollama"
    ollama_url: str = "http://localhost:11434"
    llm_model: str = "llama3.2:3b"
    fraud_medium_threshold: float = 0.35
    fraud_high_threshold: float = 0.60

    @property
    def evidence_schema_path(self) -> Path:
        return self.repo_root / "contracts" / "evidence-store.schema.json"

    @property
    def default_contract_path(self) -> Path:
        return self.repo_root / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"

    @property
    def vehide_dir(self) -> Path:
        return self.repo_root / "data" / "vehide"

    @property
    def vehide_model_path(self) -> Path:
        return self.repo_root / "models" / "vehide_damage_model.joblib"

    @property
    def fraud_model_path(self) -> Path:
        return self.repo_root / "models" / "fraud_scorer.joblib"

    @property
    def results_dir(self) -> Path:
        return self.repo_root / "results"

    @property
    def report_figures_dir(self) -> Path:
        return self.repo_root / "report" / "figures"

    @classmethod
    def from_env(cls, repo_root: Path | None = None) -> "Settings":
        root = repo_root or _repo_root()
        _load_dotenv_if_present(root / ".env")
        return cls(
            repo_root=root,
            llm_mode=os.getenv("VERICLAIM_LLM_MODE", "local").lower(),
            ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
            llm_model=os.getenv("LLM_MODEL", "llama3.2:3b"),
            fraud_medium_threshold=float(os.getenv("FRAUD_MEDIUM_THRESHOLD", "0.35")),
            fraud_high_threshold=float(os.getenv("FRAUD_HIGH_THRESHOLD", "0.60")),
        )
