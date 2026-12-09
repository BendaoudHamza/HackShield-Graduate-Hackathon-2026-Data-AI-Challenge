"""Append-only investigation records and versioned decisions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"


def upgrade():
    op.create_table(
        "decision_versions",
        sa.Column(
            "claim_id", sa.String, sa.ForeignKey("claims.claim_id"), primary_key=True
        ),
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column("evidence_version", sa.Integer, nullable=False),
        sa.Column(
            "job_id", sa.String, sa.ForeignKey("processing_jobs.job_id"), nullable=False
        ),
        sa.Column("actor", sa.String, nullable=False),
        sa.Column("action", sa.String, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("detail", JSONB, nullable=False),
        sa.Column("evidence", JSONB),
    )
    op.create_table(
        "investigation_events",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "claim_id", sa.String, sa.ForeignKey("claims.claim_id"), nullable=False
        ),
        sa.Column("version", sa.Integer),
        sa.Column("actor", sa.String, nullable=False),
        sa.Column("kind", sa.String, nullable=False),
        sa.Column("detail", JSONB, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_investigation_events_claim_id", "investigation_events", ["claim_id"]
    )
    op.execute("""INSERT INTO decision_versions
        (claim_id,version,evidence_version,job_id,actor,action,created_at,detail,evidence)
        SELECT d.claim_id,1,1,d.job_id,'pipeline','automated',
          COALESCE((j.events->-1->>'at')::timestamptz,now()),
          jsonb_build_object('decision',d.payload,'origin','phase4_import'),d.evidence_store
        FROM decisions d JOIN processing_jobs j ON d.job_id=j.job_id""")
    op.execute("""CREATE FUNCTION cs_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'immutable investigation record'; END $$""")
    for table in ("decision_versions", "investigation_events"):
        op.execute(
            f"CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION cs_immutable()"
        )


def downgrade():
    op.drop_table("investigation_events")
    op.drop_table("decision_versions")
    op.execute("DROP FUNCTION cs_immutable()")
