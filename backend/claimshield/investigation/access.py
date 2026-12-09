"""Server-managed investigator grants. Credentials are supplied only by a trusted client."""

import hashlib
import hmac
import json
import os
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field, TypeAdapter

from ..models import Identifier, Model


class Grant(Model):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    claims: list[Identifier | Literal["*"]]
    reviewer: bool = False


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
    digest = hashlib.sha256(
        (credentials.credentials if credentials else "").encode()
    ).hexdigest()
    for name, grant in grants.items():
        if credentials and hmac.compare_digest(digest, grant.sha256):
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
    """When grants are enabled, also close the older local integration routes."""
    if not os.getenv("INVESTIGATOR_GRANTS_JSON"):
        return
    user = identity(await HTTPBearer(auto_error=False)(request))
    _, grant = user
    cid = request.path_params.get("claim_id")
    if cid:
        authorize(user, cid)
    endpoint = request.url.path.rstrip("/").split("/")[-1]
    # Collection, ingestion and cross-claim investigation responses have global scope.
    if (
        not cid
        or endpoint in {"graph", "fraud"}
        or (request.method != "GET" and endpoint != "simulate")
    ) and "*" not in grant.claims:
        raise HTTPException(403, "global_permission_required")
    if request.method != "GET" and endpoint != "simulate" and not grant.reviewer:
        raise HTTPException(403, "reviewer_permission_required")
