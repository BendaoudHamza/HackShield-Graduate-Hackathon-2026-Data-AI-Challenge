"""Sign-in for the insurer workspace, and the role checks every staff route uses.

A person signs in with a username and a password (POST /auth/login). The server makes a random session token,
keeps only its SHA-256 in `staff_sessions`, and gives the token to the browser in an HttpOnly cookie (JavaScript
cannot read it). Each staff request reads the cookie (or an `Authorization: Bearer` header, for scripts), finds the
session, and takes the role from the database row: nothing the browser says about its role is trusted.

- no cookie, an unknown or expired session  -> 401
- signed in, but the role may not do this    -> 403
- a cookie request that changes data must come from an allowed origin (the portal), or it gets 403: a page on
  another site cannot use the cookie to act for a signed-in person (cross-site request forgery).

Passwords are hashed with scrypt (Python standard library) and a random salt. The three demo accounts are created
at start-up when they do not exist; their password comes from VERICLAIM_DEMO_PASSWORD.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from vericlaim.config import get_settings
from vericlaim.db import ClaimEventRow, StaffSessionRow, StaffUserRow, get_session, new_session

Role = Literal["claims_handler", "fraud_analyst", "admin"]
ROLES: tuple[Role, ...] = ("claims_handler", "fraud_analyst", "admin")
COOKIE = "vericlaim_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# username, name shown, role
DEMO_USERS: tuple[tuple[str, str, Role], ...] = (
    ("handler", "Claire Martin", "claims_handler"),
    ("analyst", "Karim Benali", "fraud_analyst"),
    ("admin", "Sam Admin", "admin"),
)


# --------------------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    """scrypt with a random 16-byte salt, written as 'scrypt$<salt>$<hash>' in hex."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    """True when the password gives the stored hash. Compared in constant time."""
    try:
        kind, salt, digest = stored.split("$")
    except ValueError:
        return False
    if kind != "scrypt":
        return False
    candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(candidate.hex(), digest)


def seed_demo_users(session: Session) -> None:
    """Create the demo accounts that do not exist yet. An existing account (and its password) is never changed."""
    password = get_settings().demo_password
    existing = set(session.scalars(select(StaffUserRow.username)))
    for username, name, role in DEMO_USERS:
        if username not in existing:
            session.add(StaffUserRow(username=username, display_name=name, role=role,
                                     password_hash=hash_password(password)))
    session.commit()


# --------------------------------------------------------------------------- sessions


class Staff(BaseModel):
    """The signed-in person, as the routes see them."""

    username: str
    name: str
    role: Role


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _token(request: Request) -> str | None:
    """The session token: the cookie, or 'Authorization: Bearer <token>'."""
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return request.cookies.get(COOKIE)


def _check_origin(request: Request) -> None:
    """A cookie request that changes data must come from one of the allowed origins (CSRF protection)."""
    if request.method in SAFE_METHODS or request.headers.get("authorization"):
        return
    origin = request.headers.get("origin")
    if origin is not None and origin not in get_settings().cors_origins:
        raise HTTPException(status_code=403, detail="request from an origin that is not allowed")


ROLE_HEADER = "x-role"
ROLE_COOKIE = "vericlaim_role"  # set by the workspace, so <img> requests carry the role too


def _staff_for_role(request: Request) -> Staff:
    """Without login: the demo person of the role the workspace sends (X-Role header, or the vericlaim_role cookie).
    401 when no known role is sent.
    """
    role = (request.headers.get(ROLE_HEADER) or request.cookies.get(ROLE_COOKIE) or "").strip()
    person = next(((u, n, r) for u, n, r in DEMO_USERS if r == role), None)
    if person is None:
        raise HTTPException(status_code=401, detail="choose a role first")
    username, name, role = person
    return Staff(username=username, name=name, role=role)


def current_staff(request: Request) -> Staff:
    """The person using the workspace. With login (require_login): from the session in the database, 401 when there is
    none or it expired. Without login (the default for now): from the role the workspace sends, no password.

    The session is read in its own short transaction, closed before the route runs: the route's session holds no
    lock on the staff tables (a demo reset drops tables while the request is still open).
    """
    if not get_settings().require_login:
        staff = _staff_for_role(request)
        _check_origin(request)
        return staff
    token = _token(request)
    if not token:
        raise HTTPException(status_code=401, detail="sign in first")
    with new_session() as session:
        row = session.get(StaffSessionRow, _token_hash(token))
        if row is None or row.expires_at <= datetime.now(UTC):
            raise HTTPException(status_code=401, detail="your session has ended, sign in again")
        user = session.get(StaffUserRow, row.username)
        if user is None or user.role not in ROLES:
            raise HTTPException(status_code=401, detail="sign in first")
        staff = Staff(username=user.username, name=user.display_name, role=user.role)  # type: ignore[arg-type]
    _check_origin(request)
    return staff


StaffDep = Annotated[Staff, Depends(current_staff)]


def require_role(*roles: Role) -> Callable[[Staff], Staff]:
    """A dependency that lets through only the given roles (403 for the others)."""

    def check(staff: StaffDep) -> Staff:
        if staff.role not in roles:
            names = " or ".join(r.replace("_", " ") for r in roles)
            raise HTTPException(status_code=403, detail=f"only the {names} role can do this")
        return staff

    return check


AdminDep = Annotated[Staff, Depends(require_role("admin"))]
HandlerDep = Annotated[Staff, Depends(require_role("claims_handler", "admin"))]


def log_event(session: Session, claim_id: str, kind: str, staff: Staff | None, **detail: object) -> None:
    """Add one line to the claim's history (the caller commits)."""
    session.add(ClaimEventRow(claim_id=claim_id, kind=kind, actor=staff.username if staff else "system",
                              role=staff.role if staff else None, detail=detail))


# --------------------------------------------------------------------------- routes


class Login(BaseModel):
    username: str
    password: str


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Staff)
def login(body: Login, request: Request, response: Response,
          session: Annotated[Session, Depends(get_session)]) -> Staff:
    """Check the password, open a session and set the cookie. The same message for a wrong name or password."""
    _check_origin(request)
    user = session.get(StaffUserRow, body.username.strip().lower())
    if user is None or not check_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="wrong username or password")
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    session.execute(delete(StaffSessionRow).where(StaffSessionRow.expires_at <= now))  # forget ended sessions
    session.add(StaffSessionRow(token_sha256=_token_hash(token), username=user.username,
                                expires_at=now + timedelta(hours=settings.session_hours)))
    session.commit()
    response.set_cookie(COOKIE, token, max_age=settings.session_hours * 3600, httponly=True, samesite="lax",
                        secure=settings.secure_cookies, path="/")
    response.headers["X-Session-Token"] = token  # for scripts and tests; browsers use the cookie
    return Staff(username=user.username, name=user.display_name, role=user.role)  # type: ignore[arg-type]


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, session: Annotated[Session, Depends(get_session)]) -> None:
    """End the session on the server and delete the cookie."""
    token = _token(request)
    if token:
        session.execute(delete(StaffSessionRow).where(StaffSessionRow.token_sha256 == _token_hash(token)))
        session.commit()
    response.delete_cookie(COOKIE, path="/")


class Mode(BaseModel):
    login_required: bool


@router.get("/mode", response_model=Mode)
def mode() -> Mode:
    """Whether the workspace asks for a password (true) or only for a role (false)."""
    return Mode(login_required=get_settings().require_login)


@router.get("/me", response_model=Staff)
def me(staff: StaffDep) -> Staff:
    """Who is signed in (401 when nobody is)."""
    return staff
