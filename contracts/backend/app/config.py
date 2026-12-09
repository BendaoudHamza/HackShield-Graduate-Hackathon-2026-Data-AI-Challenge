"""Configuration centrale de VeriClaim (HackShield E2).

Toutes les valeurs sont surchargées par variables d'environnement (.env local).
Aucun secret n'est commis : voir .env.example à la racine du dépôt.
"""
from __future__ import annotations

import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Paramètres applicatifs (12-factor)."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        env_prefix="VERICLAIM_",
    )

    # ------------------------------------------------------------------ app
    app_name: str = "VeriClaim"
    app_version: str = "1.0.0"
    environment: str = "development"
    api_prefix: str = "/api"

    # ------------------------------------------------------------ database
    # SQLite en développement local, PostgreSQL en production (docker-compose).
    database_url: str = f"sqlite:///{REPO_ROOT / 'backend' / 'vericlaim.db'}"

    # ------------------------------------------------------------- security
    # Défaut de DÉVELOPPEMENT uniquement (≥32 octets pour HMAC-SHA256).
    # En production, JWT_SECRET doit être surchargé dans le .env local.
    jwt_secret: str = "change-me-vericlaim-development-only-0123456789abcdef"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    cors_origins: str = "*"

    # -------------------------------------------------------------- uploads
    upload_dir: Path = REPO_ROOT / "backend" / "uploads"
    max_upload_mb: int = 25
    allowed_extensions: str = "pdf,png,jpg,jpeg,svg,txt,json,md"

    # ------------------------------------------------------------------ OCR
    tessdata_prefix: Path = Path(__file__).resolve().parent.parent / "tessdata"
    ocr_language: str = "fra+eng"

    # ------------------------------------------------------------- pipeline
    # Seuil au-delà duquel le score de fraude (0-100) déclenche une revue fraude.
    fraud_review_threshold: int = 45
    # Confiance minimale de l'arbitre pour une décision automatique.
    min_confidence_auto: float = 0.60
    # Écart maximal (EUR) entre montant déclaré et devis avant contradiction.
    amount_tolerance_eur: int = 150
    # Écart maximal (jours) entre date sinistre et date devis avant signal.
    date_gap_days: int = 45

    # --------------------------------------------------------------- modèles
    ml_artifacts_dir: Path = Path(__file__).resolve().parent.parent / "ml" / "artifacts"
    vehide_dir: Path = REPO_ROOT / "data" / "vehide"

    # ------------------------------------------------------------ evaluation
    results_dir: Path = REPO_ROOT / "results"


settings = Settings()
settings.upload_dir.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("TESSDATA_PREFIX", str(settings.tessdata_prefix))
