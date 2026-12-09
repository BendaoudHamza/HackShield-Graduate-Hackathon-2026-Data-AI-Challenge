"""Immutable policy schedules and clause source locations."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_table(
        "policies",
        sa.Column("policy_id", sa.String(), primary_key=True),
        sa.Column("contract_version", sa.String(), nullable=False, unique=True),
        sa.Column("schedule", JSONB(), nullable=False),
        sa.Column("source_name", sa.String(), nullable=False),
        sa.Column("rule_digest", sa.String(), nullable=False),
    )
    op.add_column("contract_chunks", sa.Column("source_ref", sa.String()))


def downgrade():
    # Remove only clauses owned by this revision's policies.
    op.execute("DELETE FROM contract_chunks USING policies WHERE contract_chunks.contract_version = policies.contract_version")
    op.drop_column("contract_chunks", "source_ref")
    op.drop_table("policies")
