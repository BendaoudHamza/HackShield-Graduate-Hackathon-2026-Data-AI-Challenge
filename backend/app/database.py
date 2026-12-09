"""Base de données SQLAlchemy 2.0 — SQLite (dev) ou PostgreSQL (prod).

L'URL est choisie via DATABASE_URL ; docker-compose fournit PostgreSQL,
le développement local fonctionne avec SQLite sans aucune dépendance externe.
"""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """Base déclarative commune aux modèles ORM."""


def get_db() -> Generator[Session, None, None]:
    """Dépendance FastAPI : une session par requête."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Crée le schéma si nécessaire (utilisé au démarrage et en tests)."""
    from app import models_db  # noqa: F401  (enregistrement des tables)

    Base.metadata.create_all(bind=engine)
