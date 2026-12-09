"""Index claim-scoped historical facts and persist investigation reports atomically."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("CREATE SEQUENCE snapshot_publication_seq")
    op.add_column("evidence_snapshots", sa.Column("publication_order", sa.BigInteger()))
    op.alter_column(
        "evidence_snapshots",
        "publication_order",
        server_default=sa.text("nextval('snapshot_publication_seq')"),
    )
    op.add_column(
        "evidence_snapshots",
        sa.Column("history_indexed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "fraud_history_facts",
        sa.Column("claim_id", sa.String(), sa.ForeignKey("evidence_snapshots.claim_id"), primary_key=True),
        sa.Column("evidence_id", sa.String(), primary_key=True),
        sa.Column("kind", sa.String(), primary_key=True),
        sa.Column("value", sa.String(), nullable=False),
    )
    op.create_index("ix_fraud_history_lookup", "fraud_history_facts", ["kind", "value"])
    op.create_table(
        "fraud_assessments",
        sa.Column("claim_id", sa.String(), sa.ForeignKey("evidence_snapshots.claim_id"), primary_key=True),
        sa.Column("signature", sa.String(), nullable=False),
        sa.Column("assessed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("report", JSONB(), nullable=False),
        sa.Column("graph", JSONB(), nullable=False),
    )


def downgrade():
    op.drop_table("fraud_assessments")
    op.drop_table("fraud_history_facts")
    op.drop_column("evidence_snapshots", "history_indexed")
    op.drop_column("evidence_snapshots", "publication_order")
    op.execute("DROP SEQUENCE snapshot_publication_seq")
