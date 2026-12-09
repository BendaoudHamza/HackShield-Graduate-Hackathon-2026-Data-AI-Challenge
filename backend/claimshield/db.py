from decimal import Decimal
from sqlalchemy import Numeric
import os
from datetime import datetime
from functools import lru_cache

from pgvector.sqlalchemy import Vector
from sqlalchemy import BigInteger, DateTime, Index, text, ForeignKey, Text, create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class Claim(Base):
    __tablename__ = "claims"
    claim_id: Mapped[str] = mapped_column(primary_key=True)
    domain: Mapped[str]


class Attachment(Base):
    __tablename__ = "attachments"
    asset_id: Mapped[str] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), index=True)
    filename: Mapped[str]
    source_type: Mapped[str]
    content_type: Mapped[str]
    content: Mapped[bytes] = mapped_column(deferred=True)


class Snapshot(Base):
    __tablename__ = "evidence_snapshots"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    history_indexed: Mapped[bool] = mapped_column(server_default=text("false"))
    publication_order: Mapped[int | None] = mapped_column(BigInteger, server_default=text("nextval('snapshot_publication_seq')"))


class ContractChunk(Base):
    __tablename__ = "contract_chunks"
    contract_version: Mapped[str] = mapped_column(primary_key=True)
    clause_id: Mapped[str] = mapped_column(primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str | None]
    embedding_model: Mapped[str | None]
    embedding = mapped_column(Vector(), nullable=True)


@lru_cache
def engine():
    return create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True)


def session():
    with Session(engine()) as db:
        yield db


def load_attachment(db: Session, claim_id: str, asset_id: str) -> bytes:
    """Specialist-only raw asset access scoped to the requesting claim."""
    content = db.scalar(select(Attachment.content).where(
        Attachment.claim_id == claim_id, Attachment.asset_id == asset_id,
    ))
    if content is None:
        raise LookupError("missing_document")
    return content


class Policy(Base):
    __tablename__ = "policies"
    policy_id: Mapped[str] = mapped_column(primary_key=True)
    contract_version: Mapped[str]
    schedule: Mapped[dict] = mapped_column(JSONB)
    source_name: Mapped[str]
    rule_digest: Mapped[str]


class HistoryFact(Base):
    __tablename__ = "fraud_history_facts"
    __table_args__ = (Index("ix_fraud_history_lookup", "kind", "value"),)
    claim_id: Mapped[str] = mapped_column(ForeignKey("evidence_snapshots.claim_id"), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]


class FraudAssessment(Base):
    __tablename__ = "fraud_assessments"
    claim_id: Mapped[str] = mapped_column(ForeignKey("evidence_snapshots.claim_id"), primary_key=True)
    signature: Mapped[str]
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report: Mapped[dict] = mapped_column(JSONB)
    graph: Mapped[dict] = mapped_column(JSONB)


class NarrativeVector(Base):
    __tablename__ = "fraud_narrative_vectors"
    claim_id: Mapped[str] = mapped_column(ForeignKey("evidence_snapshots.claim_id"), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(primary_key=True)
    embedding = mapped_column(Vector(768), nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ImageFingerprint(Base):
    __tablename__ = "image_fingerprints"
    asset_id: Mapped[str] = mapped_column(ForeignKey("attachments.asset_id"), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), index=True)
    sha256: Mapped[str] = mapped_column(index=True)
    dhash: Mapped[str | None]


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    job_id: Mapped[str] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), unique=True)
    status: Mapped[str]
    manifest: Mapped[list] = mapped_column(JSONB)
    events: Mapped[list] = mapped_column(JSONB)
    extraction: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    runs: Mapped[int] = mapped_column(server_default=text("0"))


class DecisionRecord(Base):
    __tablename__ = "decisions"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("processing_jobs.job_id"), unique=True)
    evidence_store: Mapped[dict] = mapped_column(JSONB)
    payload: Mapped[dict] = mapped_column(JSONB)


class DecisionVersion(Base):
    __tablename__ = "decision_versions"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    evidence_version: Mapped[int]
    job_id: Mapped[str] = mapped_column(ForeignKey("processing_jobs.job_id"))
    actor: Mapped[str]
    action: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    detail: Mapped[dict] = mapped_column(JSONB)
    evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class InvestigationEvent(Base):
    __tablename__ = "investigation_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), index=True)
    version: Mapped[int | None]
    actor: Mapped[str]
    kind: Mapped[str]
    detail: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ModelInvocation(Base):
    __tablename__ = "model_invocations"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),server_default=text("now()"))
    claim_id: Mapped[str | None] = mapped_column(index=True)
    job_id: Mapped[str | None]
    trace_id: Mapped[str]
    agent: Mapped[str]
    operation: Mapped[str]
    model: Mapped[str]
    attempt: Mapped[int]
    status: Mapped[str]
    duration_ms: Mapped[float | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(20,10))


class PortalAccount(Base):
    __tablename__ = "portal_accounts"
    username: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    role: Mapped[str]
    password_hash: Mapped[str]
    active: Mapped[bool]
    manager: Mapped[str | None] = mapped_column(ForeignKey("portal_accounts.username"))
    failed: Mapped[int]
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PortalSession(Base):
    __tablename__ = "portal_sessions"
    digest: Mapped[str] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(ForeignKey("portal_accounts.username"), index=True)
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PortalCase(Base):
    __tablename__ = "portal_cases"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), primary_key=True)
    customer: Mapped[str | None] = mapped_column(ForeignKey("portal_accounts.username"))
    investigator: Mapped[str | None] = mapped_column(ForeignKey("portal_accounts.username"))
    title: Mapped[str]
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class PortalAudit(Base):
    __tablename__ = "portal_audit"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor: Mapped[str]
    action: Mapped[str]
    subject: Mapped[str]
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
