"""Seed synthetic judge accounts inside the dedicated demo Compose project."""

import os

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import PortalAccount, engine
from .auth import NewAccount, audit, hash_password


def seed(db):
    db.execute(text("SELECT pg_advisory_xact_lock(19371275)"))
    for role in ("admin", "investigator", "customer"):
        body = NewAccount(
            username=f"demo-{role}",
            email=f"{role}@demo.invalid",
            password=os.environ[f"DEMO_{role.upper()}_PASSWORD"],
            role=role,
        )
        if db.get(PortalAccount, body.username):
            continue
        db.add(PortalAccount(
            username=body.username, email=body.email, role=role, active=True,
            failed=0, password_hash=hash_password(body.password),
            manager="demo-investigator" if role == "customer" else None,
        ))
        audit(db, "demo_setup", "account_created", body.username)
        db.flush()


if __name__ == "__main__":
    with Session(engine()) as db, db.begin():
        seed(db)
