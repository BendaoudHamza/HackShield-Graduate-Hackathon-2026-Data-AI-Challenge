"""Portal identities, sessions, assignments and account administration history."""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    op.execute("""
    CREATE TABLE portal_accounts (
      username varchar PRIMARY KEY, email varchar UNIQUE NOT NULL, role varchar NOT NULL,
      password_hash varchar NOT NULL, active boolean NOT NULL,
      manager varchar REFERENCES portal_accounts(username), failed integer NOT NULL,
      locked_until timestamptz
    );
    CREATE TABLE portal_sessions (digest varchar PRIMARY KEY, username varchar NOT NULL
      REFERENCES portal_accounts(username), expires timestamptz NOT NULL);
    CREATE INDEX ix_portal_sessions_username ON portal_sessions(username);
    CREATE TABLE portal_cases (claim_id varchar PRIMARY KEY REFERENCES claims(claim_id),
      customer varchar REFERENCES portal_accounts(username), investigator varchar REFERENCES portal_accounts(username),
      title varchar NOT NULL, created timestamptz NOT NULL DEFAULT now());
    CREATE TABLE portal_audit (id bigserial PRIMARY KEY, actor varchar NOT NULL, action varchar NOT NULL,
      subject varchar NOT NULL, created timestamptz NOT NULL DEFAULT now());
    """)


def downgrade():
    op.execute(
        "DROP TABLE portal_audit, portal_cases, portal_sessions, portal_accounts"
    )
