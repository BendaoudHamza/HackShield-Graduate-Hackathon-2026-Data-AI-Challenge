"""Server-managed investigator grants. Credentials are supplied only by a trusted client."""

from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, Field, TypeAdapter

from ..models import Identifier, Model


class Grant(Model):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    claims: list[Identifier | Literal["*"]]
    reviewer: bool = False
    expires_at: AwareDatetime | None = None


def identity(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
):
    config = os.getenv("INVESTIGATOR_GRANTS_JSON")
    if not config:
        raise HTTPException(503, "investigator_access_unconfigured")
    try:
        grants = TypeAdapter(dict[Identifier, Grant]).validate_python(
            json.loads(config)
        )
    except ValueError:
        raise HTTPException(503, "investigator_access_unconfigured") from None
    if len({grant.sha256 for grant in grants.values()}) != len(grants):
        raise HTTPException(503, "investigator_access_unconfigured")
    digest = hashlib.sha256(
        (credentials.credentials if credentials else "").encode()
    ).hexdigest()
    for name, grant in grants.items():
        if (
            credentials
            and hmac.compare_digest(digest, grant.sha256)
            and (
                grant.expires_at is None
                or grant.expires_at > datetime.now(timezone.utc)
            )
        ):
            return name, grant
    raise HTTPException(
        401,
        "investigator_authentication_required",
        headers={"WWW-Authenticate": "Bearer"},
    )


def allowed(grant, cid):
    return "*" in grant.claims or cid in grant.claims


def authorize(user, cid, write=False):
    name, grant = user
    if not allowed(grant, cid):
        raise HTTPException(404, "claim_unavailable")
    if write and not grant.reviewer:
        raise HTTPException(403, "reviewer_permission_required")
    return name


async def legacy_access(request: Request):
    """Require explicit grants on the original intake and pipeline routes."""
    user = identity(await HTTPBearer(auto_error=False)(request))
    _, grant = user
    cid = request.path_params.get("claim_id")
    if cid:
        authorize(user, cid)
    endpoint = request.scope["route"].name
    # Collection, ingestion and cross-claim investigation responses have global scope.
    if (
        not cid
        or endpoint in {"graph", "fraud"}
        or (request.method != "GET" and endpoint != "simulate")
    ) and "*" not in grant.claims:
        raise HTTPException(403, "global_permission_required")
    if request.method != "GET" and endpoint != "simulate" and not grant.reviewer:
        raise HTTPException(403, "reviewer_permission_required")
