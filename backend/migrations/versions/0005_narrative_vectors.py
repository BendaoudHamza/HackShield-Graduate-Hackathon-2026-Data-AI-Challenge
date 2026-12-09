"""Cache model-scoped narrative embeddings for contextual historical graph edges."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0005"
down_revision = "0004"


def upgrade():
    op.create_table(
        "fraud_narrative_vectors",
        sa.Column("claim_id", sa.String(), sa.ForeignKey("evidence_snapshots.claim_id"), primary_key=True),
        sa.Column("evidence_id", sa.String(), primary_key=True),
        sa.Column("model", sa.String(), primary_key=True),
        sa.Column("embedding", Vector(768)),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("fraud_narrative_vectors")
