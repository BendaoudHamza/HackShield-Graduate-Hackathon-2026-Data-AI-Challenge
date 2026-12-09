"""Record individual model attempts independently of claim processing transactions."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.create_table(
        "model_invocations",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("claim_id", sa.String),
        sa.Column("job_id", sa.String),
        *[
            sa.Column(k, sa.String, nullable=False)
            for k in ("trace_id", "agent", "operation", "model", "status")
        ],
        sa.Column("attempt", sa.Integer, nullable=False),
        sa.Column("duration_ms", sa.Float),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("cost_usd", sa.Numeric(20, 10)),
    )
    op.create_index("ix_model_invocations_claim_id", "model_invocations", ["claim_id"])


def downgrade():
    op.drop_table("model_invocations")
