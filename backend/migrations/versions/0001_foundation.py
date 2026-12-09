"""Initialize evidence snapshots and versioned contract clauses."""

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "evidence_snapshots",
        sa.Column("claim_id", sa.String(), primary_key=True),
        sa.Column("payload", JSONB(), nullable=False),
    )
    op.create_table(
        "contract_chunks",
        sa.Column("contract_version", sa.String(), primary_key=True),
        sa.Column("clause_id", sa.String(), primary_key=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding_model", sa.String()),
        sa.Column("embedding", Vector()),
    )


def downgrade():
    op.drop_table("contract_chunks")
    op.drop_table("evidence_snapshots")
    # The extension can be shared by other applications in this database.
