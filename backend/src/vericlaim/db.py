"""Postgres tables for step 1 (intake + validation) and the step 2 agents (images, documents).

claims             one row per claim, the claims.json fields flattened into columns,
                   plus the result of step 1 (status, error_state, validation_errors,
                   missing_documents)
policies           data/synthetic-dataset/policies.json, one row per policy
attachment_files   the bytes of every file a claim lists in `attachments`, keyed by
                   the same path, so later steps can read files from Postgres alone
document_extractions  step 2: the fields read in each document by the document model
claims_json        a view that returns each claim in the exact claims.json shape
evidences          the facts found by the step 2 agents (contracts/evidence-store.schema.json), one row per record
agent_runs         one row each time an agent runs on a claim: ok or error, which model, how many records
contract_versions  each version of the general conditions (the contract), loaded from Markdown
clauses            the clauses of each version, one row per clause (C-01...), quoted word for word
decisions          each decision of the arbiter, with the EvidenceStore it read (a claim decided again gets a new row)
staff_users        the insurer staff who can sign in to the workspace, with their role and a scrypt password hash
staff_sessions     one row per signed-in browser: the SHA-256 of its session token, who it is, and when it expires
claim_events       the history of a claim: a decision confirmed or overridden, a file downloaded... who, what, when
email_outbox       every email the system sends (or would send, when no mail server is set up)
reviews            what a person did with a decision: confirmed or overrode it, cleared or confirmed a suspicion
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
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
    contract_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")  # general conditions
    holder_name: Mapped[str | None] = mapped_column(Text)  # the policyholder
    vehicle_plate: Mapped[str | None] = mapped_column(Text)  # the insured car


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
    contact_email: Mapped[str | None] = mapped_column(Text)  # where the confirmation and the letter are sent
    contact_phone: Mapped[str | None] = mapped_column(Text)
    locale: Mapped[str | None] = mapped_column(Text)  # en | fr: the language of the portal, for the emails
    assigned_to: Mapped[str | None] = mapped_column(Text)  # the staff username who has the claim (worklist.py)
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
    seconds: Mapped[float | None] = mapped_column(Float)  # how long the run took
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DecisionRow(Base):
    """Table `decisions`: one row each time the arbiter decides a claim; the latest row counts. `record` is the
    DecisionRecord and `store` the EvidenceStore it was made from, so a decision can be checked against exactly what
    the arbiter saw.
    """
    __tablename__ = "decisions"

    decision_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(Text, ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False,
                                          index=True)
    decision: Mapped[str] = mapped_column(Text, nullable=False)  # covered | not_covered | undetermined
    route: Mapped[str] = mapped_column(Text, nullable=False)  # automatic | human_review | fraud_review
    fraud_risk: Mapped[str] = mapped_column(Text, nullable=False)
    rule: Mapped[int] = mapped_column(Integer, nullable=False)  # the line of the routing table that decided
    record: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    store: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReviewRow(Base):
    """Table `reviews`: one row each time a person acts on a decision (reviews.py). Rows are only added; the
    arbiter's decision is never changed, and a claim decided again starts with no review.
    """
    __tablename__ = "reviews"

    review_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(Text, ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False,
                                          index=True)
    decision_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("decisions.decision_id", ondelete="CASCADE"),
                                             nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)  # claims_handler | fraud_analyst
    reviewer: Mapped[str] = mapped_column(Text, nullable=False)  # the name the person typed
    action: Mapped[str] = mapped_column(Text, nullable=False)  # see reviews.Action
    decision: Mapped[str | None] = mapped_column(Text)  # covered | not_covered, set by confirm and override
    eligible_amount_eur: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContractVersionRow(Base):
    """Table `contract_versions`: one row per version of the general conditions. A version is never changed: a new
    text is a new version, so a decision always cites the text it was made with.
    """
    __tablename__ = "contract_versions"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source_name: Mapped[str] = mapped_column(Text, nullable=False)  # the file it was read from
    sha256: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClauseRow(Base):
    """Table `clauses`: one row per clause of a contract version, with its text exactly as written."""
    __tablename__ = "clauses"

    version: Mapped[int] = mapped_column(Integer, ForeignKey("contract_versions.version", ondelete="CASCADE"),
                                         primary_key=True)
    clause_id: Mapped[str] = mapped_column(Text, primary_key=True)  # C-01
    title: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # order in the document



class DocumentExtractionRow(Base):
    """Table `document_extractions`: what the document model read in one document of one claim (step 2).
    One row per (claim_id, path). Each field has its own column; null means 'not written in the document'.
    `checks` lists every check run on the answer, `raw_output` keeps the model's answer as it came.
    """

    __tablename__ = "document_extractions"

    claim_id: Mapped[str] = mapped_column(Text, ForeignKey("claims.claim_id", ondelete="CASCADE"), primary_key=True)
    path: Mapped[str] = mapped_column(Text, primary_key=True)  # same text as in claims.attachments
    sha256: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)  # ok | extraction_failed
    error: Mapped[str | None] = mapped_column(Text)
    # what was read
    declared_type: Mapped[str | None] = mapped_column(Text)  # the portal slot the customer chose, null for the dataset
    title: Mapped[str | None] = mapped_column(Text)  # the heading, copied exactly; document_type is decided from it
    source_refs: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)  # field -> page/label
    document_type: Mapped[str | None] = mapped_column(Text)  # repair_estimate|invoice|expert_report|constat|other
    document_date: Mapped[date | None] = mapped_column(Date)
    incident_date: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(Text)
    issuer: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    vehicle_make_model: Mapped[str | None] = mapped_column(Text)
    vehicle_plate: Mapped[str | None] = mapped_column(Text)
    third_party_plate: Mapped[str | None] = mapped_column(Text)
    third_party_insurer: Mapped[str | None] = mapped_column(Text)
    damage_zone: Mapped[str | None] = mapped_column(Text)
    damaged_parts: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    line_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    total_excl_tax: Mapped[float | None] = mapped_column(Numeric)
    vat: Mapped[float | None] = mapped_column(Numeric)
    total_incl_tax: Mapped[float | None] = mapped_column(Numeric)
    currency: Mapped[str | None] = mapped_column(Text)  # ISO code: EUR, MAD, USD...
    # how much to trust it
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    rules_agree: Mapped[bool | None] = mapped_column(Boolean)  # the rules reader read the same total/date
    confidence: Mapped[float] = mapped_column(Numeric, nullable=False)  # 0..1, see documents.confidence_score
    raw_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # how it was read
    input_kind: Mapped[str | None] = mapped_column(Text)  # text | pdf_pages | image
    pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    seconds: Mapped[float] = mapped_column(Numeric, nullable=False, default=0)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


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


class StaffUserRow(Base):
    """Table `staff_users`: one row per person who can sign in to the insurer workspace."""
    __tablename__ = "staff_users"

    username: Mapped[str] = mapped_column(Text, primary_key=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)  # claims_handler | fraud_analyst | admin
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)  # scrypt$<salt hex>$<hash hex>
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StaffSessionRow(Base):
    """Table `staff_sessions`: one row per signed-in browser. Only the SHA-256 of the token is kept, so a copy of
    the table cannot be used to sign in.
    """
    __tablename__ = "staff_sessions"

    token_sha256: Mapped[str] = mapped_column(Text, primary_key=True)
    username: Mapped[str] = mapped_column(Text, ForeignKey("staff_users.username", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ClaimEventRow(Base):
    """Table `claim_events`: the history of a claim, one row per thing a person did on it."""
    __tablename__ = "claim_events"

    event_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(Text, ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # decision_confirmed | decision_overridden | download...
    actor: Mapped[str] = mapped_column(Text, nullable=False)  # the username, or "customer" / "system"
    role: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EmailRow(Base):
    """Table `email_outbox`: every email, sent or not. `sent` is false when no mail server is set up."""
    __tablename__ = "email_outbox"

    email_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str | None] = mapped_column(Text)
    to_address: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LetterRow(Base):
    """Table `letters`: the letter that tells the customer a decision (letter.py). A draft until it is signed; a
    signed letter is never changed (a correction is a new letter). `email_id` is its email in the outbox.
    """
    __tablename__ = "letters"

    letter_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(Text, ForeignKey("claims.claim_id", ondelete="CASCADE"), nullable=False,
                                          index=True)
    decision_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("decisions.decision_id", ondelete="CASCADE"),
                                             nullable=False)
    review_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("reviews.review_id", ondelete="CASCADE"))
    outcome: Mapped[str] = mapped_column(Text, nullable=False)  # covered | not_covered
    amount_eur: Mapped[float | None] = mapped_column(Float)
    locale: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)  # the records it is built on
    contract_version: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, nullable=False)  # draft | sent
    signed_by: Mapped[str | None] = mapped_column(Text)  # the claims handler; null when sent by the system
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClaimDeletionRow(Base):
    """Table `claim_deletions`: one row per claim the Admin deleted. The claim, its files and its history are gone,
    so this is the only trace: who, when, why, and a few facts to recognise the claim. No foreign key: the claim
    no longer exists.
    """
    __tablename__ = "claim_deletions"

    deletion_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


STAFF_TABLES = frozenset({"staff_users", "staff_sessions"})
# Tables a demo reset keeps: the staff accounts and sessions, and the record of deleted claims (an audit trail).
KEPT_ON_RESET = STAFF_TABLES | {"claim_deletions"}
# Columns added after their table was first created: (table, column, SQL type).
ADDED_COLUMNS = (
    ("attachment_files", "phash", "text"),
    ("policies", "contract_version", "integer not null default 1"),
    ("agent_runs", "seconds", "double precision"),
    ("policies", "holder_name", "text"),
    ("policies", "vehicle_plate", "text"),
    ("claims", "contact_email", "text"),
    ("claims", "contact_phone", "text"),
    ("claims", "assigned_to", "text"),
    ("claims", "locale", "text"),
)


@lru_cache
def get_engine() -> Engine:
    """Return the connection to Postgres. It is created once, then reused."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def _sessions() -> sessionmaker[Session]:
    """Return the factory that opens database sessions. It is created once, then reused."""
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def init_db(reset: bool = False) -> None:
    """Create the tables and the claims_json view if they do not exist yet. With reset=True the claim, policy and
    contract tables are deleted first, so that data is lost; the staff accounts, their sessions and the record of
    deleted claims are kept.
    """
    engine = get_engine()
    with engine.begin() as conn:
        if reset:
            # The demo data goes; the staff accounts and their sessions stay (nobody is signed out by a reset).
            conn.execute(text("drop view if exists claims_json"))
            Base.metadata.drop_all(conn, tables=[t for t in Base.metadata.sorted_tables if t.name not in KEPT_ON_RESET])
        Base.metadata.create_all(conn)
        # create_all never changes a table that already exists: add the newer columns to older databases. Only a
        # column that is really missing is added, so a normal start takes no lock on tables other sessions read.
        present = {(t, c) for t, c in conn.execute(text(
            "select table_name, column_name from information_schema.columns where table_schema = current_schema()"))}
        for table, column, kind in ADDED_COLUMNS:
            if (table, column) not in present:
                conn.execute(text(f"alter table {table} add column if not exists {column} {kind}"))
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
