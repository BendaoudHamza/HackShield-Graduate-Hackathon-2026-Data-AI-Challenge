"""Postgres tables for step 1 (intake + validation) and the step 2 agents.

claims             one row per claim, the claims.json fields flattened into columns,
                   plus the result of step 1 (status, error_state, validation_errors,
                   missing_documents)
policies           data/synthetic-dataset/policies.json, one row per policy
attachment_files   the bytes of every file a claim lists in `attachments`, keyed by
                   the same path, so later steps can read files from Postgres alone
claims_json        a view that returns each claim in the exact claims.json shape
evidences          the facts found by the step 2 agents (contracts/evidence-store.schema.json), one row per record
agent_runs         one row each time an agent runs on a claim: ok or error, which model, how many records
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Date,
    DateTime,
    Engine,
    Float,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    Text,
    create_engine,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from vericlaim.config import get_settings


class Base(DeclarativeBase):
    """Parent class of every table below (SQLAlchemy needs it to know the tables)."""
    pass


class PolicyRow(Base):
    """Table `policies`: one row per policy of policies.json."""
    __tablename__ = "policies"

    policy_id: Mapped[str] = mapped_column(Text, primary_key=True)
    product: Mapped[str | None] = mapped_column(Text)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date] = mapped_column(Date, nullable=False)
    coverage: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    deductible_eur: Mapped[float] = mapped_column(Numeric, nullable=False)


class ClaimRow(Base):
    """Table `claims`: one row per claim. First the claims.json fields, then the result of step 1."""
    __tablename__ = "claims"

    # claims.json fields
    claim_id: Mapped[str] = mapped_column(Text, primary_key=True)
    policy_id: Mapped[str | None] = mapped_column(Text)
    incident_date: Mapped[date | None] = mapped_column(Date)
    incident_type: Mapped[str | None] = mapped_column(Text)
    incident_description: Mapped[str | None] = mapped_column(Text)
    incident_location: Mapped[str | None] = mapped_column(Text)
    estimated_amount_eur: Mapped[float | None] = mapped_column(Numeric)
    attachments: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    reported_by: Mapped[str | None] = mapped_column(Text)
    # result of step 1
    status: Mapped[str] = mapped_column(Text, nullable=False)  # received | human_review
    error_state: Mapped[str | None] = mapped_column(Text)  # invalid_input | null
    validation_errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    missing_documents: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AttachmentFileRow(Base):
    """Table `attachment_files`: one row per file. `path` is the same text as in claims.attachments, so the two
    tables can be joined on it.
    """
    __tablename__ = "attachment_files"

    path: Mapped[str] = mapped_column(Text, primary_key=True)  # as listed in claims.attachments
    detected_type: Mapped[str] = mapped_column(Text, nullable=False)  # photo | svg | pdf | text | audio | unsupported
    content_type: Mapped[str | None] = mapped_column(Text)
    quality: Mapped[str] = mapped_column(Text, nullable=False)  # ok | low
    quality_note: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content: Mapped[bytes] = mapped_column(nullable=False)
    phash: Mapped[str | None] = mapped_column(Text)  # perceptual hash of a photo, set by the image agent


class EvidenceRow(Base):
    """Table `evidences`: one row per evidence record. An agent that runs again replaces its own records."""
    __tablename__ = "evidences"

    claim_id: Mapped[str] = mapped_column(Text, ForeignKey("claims.claim_id", ondelete="CASCADE"), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(Text, primary_key=True)
    agent: Mapped[str] = mapped_column(Text, nullable=False)  # image_agent, ...
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[str | None] = mapped_column(Text)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentRunRow(Base):
    """Table `agent_runs`: one row each time an agent runs on a claim."""
    __tablename__ = "agent_runs"

    run_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(Text, ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False)
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)  # ok | error
    model: Mapped[str | None] = mapped_column(Text)
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False)
    errors: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


CLAIMS_JSON_VIEW = """
create or replace view claims_json as
select
  c.claim_id,
  c.status,
  c.error_state,
  c.missing_documents,
  jsonb_strip_nulls(jsonb_build_object(
    'claim_id', c.claim_id,
    'policy_id', c.policy_id,
    'incident', jsonb_build_object(
      'date', c.incident_date,
      'type', c.incident_type,
      'description', c.incident_description,
      'location', c.incident_location),
    'estimated_amount_eur', c.estimated_amount_eur,
    'attachments', to_jsonb(c.attachments),
    'reported_by', c.reported_by)) as claim
from claims c
"""


@lru_cache
def get_engine() -> Engine:
    """Return the connection to Postgres. It is created once, then reused."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def _sessions() -> sessionmaker[Session]:
    """Return the factory that opens database sessions. It is created once, then reused."""
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def init_db(reset: bool = False) -> None:
    """Create the tables and the claims_json view if they do not exist yet. With reset=True they are deleted
    first, so all the data is lost.
    """
    engine = get_engine()
    with engine.begin() as conn:
        if reset:
            conn.execute(text("drop view if exists claims_json"))
            Base.metadata.drop_all(conn)
        Base.metadata.create_all(conn)
        # create_all never changes a table that already exists: add the step 2 column to older databases.
        conn.execute(text("alter table attachment_files add column if not exists phash text"))
        conn.execute(text(CLAIMS_JSON_VIEW))


def get_session() -> Iterator[Session]:
    """Give a database session to one FastAPI request, and close it when the request ends."""
    with _sessions()() as session:
        yield session


def new_session() -> Session:
    """Open a database session outside FastAPI (used by the load command). Use it in a `with` block so it gets
    closed.
    """
    return _sessions()()
