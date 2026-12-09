import os
from functools import lru_cache

from pgvector.sqlalchemy import Vector
from sqlalchemy import Text, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class Snapshot(Base):
    __tablename__ = "evidence_snapshots"
    claim_id: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB)


class ContractChunk(Base):
    __tablename__ = "contract_chunks"
    contract_version: Mapped[str] = mapped_column(primary_key=True)
    clause_id: Mapped[str] = mapped_column(primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str | None]
    embedding = mapped_column(Vector(), nullable=True)


@lru_cache
def engine():
    return create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)


def session():
    with Session(engine()) as db:
        yield db
