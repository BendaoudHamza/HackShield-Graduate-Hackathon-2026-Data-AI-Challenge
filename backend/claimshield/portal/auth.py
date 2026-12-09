"""Password-backed browser sessions. Run this module inside the API to provision the first administrator."""

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field
from sqlalchemy import delete, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import PortalAccount, PortalAudit, PortalSession, engine, session
from ..models import Model

Database = Annotated[Session, Depends(session)]
Role = Literal["admin", "investigator", "customer"]
Username = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,47}$")]
Password = Annotated[str, Field(min_length=12, max_length=256)]
COOKIE = "claimshield_session"


def guard(request: Request):
    if request.method != "GET" and request.headers.get("x-portal-request") != "1":
        raise HTTPException(403, "portal_request_required")


router = APIRouter(
    prefix="/portal-api", dependencies=[Depends(guard)], tags=["portals"]
)


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024
    ).hex()


def hash_password(password):
    salt = secrets.token_bytes(16)
    return salt.hex() + "." + derive(password, salt)


DUMMY = hash_password(secrets.token_urlsafe(24))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def public(a):
    return {
        "username": a.username,
        "email": a.email,
        "role": a.role,
        "active": a.active,
        "manager": a.manager,
    }


def audit(db, actor, action, subject):
    db.add(PortalAudit(actor=actor, action=action, subject=subject))


def current(request: Request, db: Database):
    token = request.cookies.get(COOKIE, "")
    account = db.scalar(
        select(PortalAccount)
        .join(PortalSession)
        .where(
            PortalSession.digest == digest(token),
            PortalSession.expires > datetime.now(timezone.utc),
            PortalAccount.active.is_(True),
        )
    )
    if not account:
        raise HTTPException(401, "sign_in_required")
    return account


User = Annotated[PortalAccount, Depends(current)]


def require(user, *roles):
    if user.role not in roles:
        raise HTTPException(403, "permission_denied")


class Login(Model):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


@router.post("/login")
def login(body: Login, response: Response, db: Database):
    ident = body.identifier.strip().lower()
    a = db.scalar(
        select(PortalAccount)
        .where(or_(PortalAccount.username == ident, PortalAccount.email == ident))
        .with_for_update()
    )
    now = datetime.now(timezone.utc)
    salt, expected = (a.password_hash if a else DUMMY).split(".")
    if a and a.locked_until and a.locked_until > now:
        raise HTTPException(429, "try_again_later")
    valid = hmac.compare_digest(expected, derive(body.password, bytes.fromhex(salt)))
    if not valid or not a or not a.active:
        if a:
            a.failed += 1
            if a.failed >= 8:
                a.failed = 0
                a.locked_until = now + timedelta(minutes=10)
            db.commit()
        raise HTTPException(401, "invalid_credentials")
    a.failed, a.locked_until = 0, None
    token = secrets.token_urlsafe(32)
    db.execute(delete(PortalSession).where(PortalSession.expires <= now))
    db.add(
        PortalSession(
            digest=digest(token), username=a.username, expires=now + timedelta(hours=8)
        )
    )
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=os.getenv("PORTAL_HTTPS") == "1",
        max_age=28800,
    )
    return public(a)


@router.get("/me")
def me(user: User):
    return public(user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Database):
    db.execute(
        delete(PortalSession).where(
            PortalSession.digest == digest(request.cookies.get(COOKIE, ""))
        )
    )
    db.commit()
    response.delete_cookie(COOKIE)
    return {"signed_out": True}


class NewAccount(Model):
    username: Username
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: Password
    role: Role


def create(db, body, actor, manager=None):
    a = PortalAccount(
        username=body.username,
        email=body.email.lower(),
        role=body.role,
        manager=manager,
        password_hash=hash_password(body.password),
        active=True,
        failed=0,
    )
    db.add(a)
    audit(db, actor, "account_created", a.username)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "username_or_email_in_use") from None
    return public(a)


if __name__ == "__main__":
    with Session(engine()) as db:
        db.execute(text("SELECT pg_advisory_xact_lock(19371274)"))
        if db.scalar(
            select(PortalAccount.username).where(PortalAccount.role == "admin")
        ):
            raise SystemExit("Administrator already exists")
        password = secrets.token_urlsafe(20)
        create(
            db,
            NewAccount(
                username="admin",
                email="admin@claimshield.local",
                password=password,
                role="admin",
            ),
            "bootstrap",
        )
        print("Username: admin\nPassword: " + password)
