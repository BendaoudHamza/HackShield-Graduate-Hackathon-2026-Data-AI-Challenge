"""Add claim intake and preserve the parents of existing immutable snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    op.create_table(
        "claims",
        sa.Column("claim_id", sa.String(), primary_key=True),
        sa.Column("domain", sa.String(), nullable=False),
    )
    op.execute("INSERT INTO claims (claim_id, domain) SELECT claim_id, payload->>'domain' FROM evidence_snapshots")
    op.create_foreign_key("fk_snapshot_claim", "evidence_snapshots", "claims", ["claim_id"], ["claim_id"])
    op.create_table(
        "attachments",
        sa.Column("asset_id", sa.String(), primary_key=True),
        sa.Column("claim_id", sa.String(), sa.ForeignKey("claims.claim_id"), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("source_type", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_attachments_claim_id", "attachments", ["claim_id"])


def downgrade():
    op.drop_table("attachments")
    op.drop_constraint("fk_snapshot_claim", "evidence_snapshots", type_="foreignkey")
    op.drop_table("claims")
