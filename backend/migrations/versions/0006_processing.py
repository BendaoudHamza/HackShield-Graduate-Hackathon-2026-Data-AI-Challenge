"""Durable jobs, immutable decision packets and the vision producer's fingerprint index."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"


def upgrade():
    op.create_table(
        "image_fingerprints",
        sa.Column(
            "asset_id",
            sa.String,
            sa.ForeignKey("attachments.asset_id"),
            primary_key=True,
        ),
        sa.Column(
            "claim_id", sa.String, sa.ForeignKey("claims.claim_id"), nullable=False
        ),
        sa.Column("sha256", sa.String, nullable=False),
        sa.Column("dhash", sa.String),
    )
    for field in ("claim_id", "sha256"):
        op.create_index("ix_image_fingerprints_" + field, "image_fingerprints", [field])
    op.create_table(
        "processing_jobs",
        sa.Column("job_id", sa.String, primary_key=True),
        sa.Column(
            "claim_id",
            sa.String,
            sa.ForeignKey("claims.claim_id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("manifest", JSONB, nullable=False),
        sa.Column("events", JSONB, nullable=False),
        sa.Column("extraction", JSONB),
        sa.Column("runs", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "decisions",
        sa.Column(
            "claim_id", sa.String, sa.ForeignKey("claims.claim_id"), primary_key=True
        ),
        sa.Column(
            "job_id",
            sa.String,
            sa.ForeignKey("processing_jobs.job_id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("evidence_store", JSONB, nullable=False),
        sa.Column("payload", JSONB, nullable=False),
    )
    # Previous snapshots may already contain the vision producer's native hash object.
    op.execute("""UPDATE evidence_snapshots SET history_indexed=false
                  WHERE payload->'evidences' @> '[{"attributes":{"field":"image_hash"}}]'::jsonb""")


def downgrade():
    op.drop_table("decisions")
    op.drop_table("processing_jobs")
    op.drop_table("image_fingerprints")
