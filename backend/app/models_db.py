"""Modèles ORM de VeriClaim.

Tables : utilisateurs, dossiers, documents, preuves, décisions,
événements d'audit et campagnes d'évaluation.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """Utilisateur de la plateforme (ajusteur ou administrateur)."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="adjuster")  # admin|adjuster
    display_name: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Claim(Base):
    """Dossier de sinistre et son état dans le workflow."""

    __tablename__ = "claims"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    policy_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    status: Mapped[str] = mapped_column(String(24), default="received", index=True)
    # received | processing | decided | failed | needs_human_review | closed
    decision: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    # COVERED | NOT_COVERED | HUMAN_REVIEW
    route: Mapped[str | None] = mapped_column(String(24), nullable=True)
    # automatic | human_review | fraud_review
    fraud_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0-100
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0-1
    error_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    form_json: Mapped[dict] = mapped_column(JSON, default=dict)
    processing_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    # Revue humaine
    review_decision: Mapped[str | None] = mapped_column(String(24), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    documents: Mapped[list["Document"]] = relationship(back_populates="claim", cascade="all,delete-orphan")
    evidences: Mapped[list["Evidence"]] = relationship(back_populates="claim", cascade="all,delete-orphan")
    decisions: Mapped[list["Decision"]] = relationship(back_populates="claim", cascade="all,delete-orphan")
    audit_events: Mapped[list["AuditEvent"]] = relationship(back_populates="claim", cascade="all,delete-orphan")


class Document(Base):
    """Pièce jointe d'un dossier et résultat de son analyse."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    claim_pk: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    doc_id: Mapped[str] = mapped_column(String(80))  # nom logique : claim-form, estimate.pdf…
    filename: Mapped[str] = mapped_column(String(255))
    doc_type: Mapped[str] = mapped_column(String(16))  # form|image|pdf|txt|contract
    mime: Mapped[str] = mapped_column(String(80), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    storage_path: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    # pending | ok | unreadable | rejected
    analysis_json: Mapped[dict] = mapped_column(JSON, default=dict)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    claim: Mapped[Claim] = relationship(back_populates="documents")


class Evidence(Base):
    """Une preuve structure de l'EvidenceStore (contrat officiel)."""

    __tablename__ = "evidences"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    claim_pk: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    evidence_id: Mapped[str] = mapped_column(String(80), index=True)
    source_type: Mapped[str] = mapped_column(String(16))  # form|image|pdf|audio|contract
    source_ref: Mapped[str] = mapped_column(String(255), default="")
    claim_text: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    claim: Mapped[Claim] = relationship(back_populates="evidences")


class Decision(Base):
    """Décision rendue par l'arbitre (historisée, jamais écrasée)."""

    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    claim_pk: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    decision: Mapped[str] = mapped_column(String(24))  # COVERED|NOT_COVERED|HUMAN_REVIEW
    route: Mapped[str] = mapped_column(String(24))
    justification: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    fraud_score_100: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    missing_info: Mapped[list] = mapped_column(JSON, default=list)
    anomalies: Mapped[list] = mapped_column(JSON, default=list)
    fraud_signals: Mapped[list] = mapped_column(JSON, default=list)
    fraud_factors: Mapped[list] = mapped_column(JSON, default=list)
    letter: Mapped[str] = mapped_column(Text, default="")
    engine: Mapped[str] = mapped_column(String(16), default="arbiter")  # arbiter|human
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    claim: Mapped[Claim] = relationship(back_populates="decisions")


class AuditEvent(Base):
    """Journal d'audit : chaque étape, erreur et modification est tracée."""

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    claim_pk: Mapped[str | None] = mapped_column(ForeignKey("claims.id"), nullable=True, index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    actor: Mapped[str] = mapped_column(String(64), default="system")
    event: Mapped[str] = mapped_column(String(64))
    level: Mapped[str] = mapped_column(String(16), default="info")  # info|warn|error
    payload: Mapped[dict] = mapped_column(JSON, default=dict)

    claim: Mapped[Claim | None] = relationship(back_populates="audit_events")


class EvaluationRun(Base):
    """Campagne d'évaluation exécutée par le harness (métriques conservées)."""

    __tablename__ = "evaluation_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    label: Mapped[str] = mapped_column(String(80), default="standard")
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    cases: Mapped[list] = mapped_column(JSON, default=list)
