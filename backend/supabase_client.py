"""Read VeriClaim data under an investigator's Supabase session."""

from __future__ import annotations

from base64 import urlsafe_b64decode
from http.client import HTTPException
from ipaddress import ip_address
import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

_REQUEST_TIMEOUT = 30
_JSON_LIMIT = 50 * 1024 * 1024
_TOKEN_LIMIT = 64 * 1024
_HEADER_VALUE = re.compile(r"[!-~]+\Z")
_JWT = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\Z")
_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*\Z")


class SupabaseError(RuntimeError):
    """A configuration, authentication, transport, or API failure."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


class _NoRedirects(HTTPRedirectHandler):
    """Keep the credentials on the configured project origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _matches_role(token: str, role: str) -> bool:
    # This local check rejects accidentally supplied admin keys or tokens.
    # Supabase verifies the signature and authorization for every request.
    if not _JWT.fullmatch(token):
        return False
    payload = token.split(".")[1]
    try:
        claims = json.loads(urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except ValueError:
        return False
    return isinstance(claims, dict) and claims.get("role") == role


def _is_loopback(hostname: str) -> bool:
    if hostname.lower() == "localhost":
        return True
    try:
        return ip_address(hostname).is_loopback
    except ValueError:
        return False


def _project_origin(project_url: str) -> str:
    project_url = project_url.strip()
    try:
        if any(character.isspace() or ord(character) < 32 for character in project_url):
            raise ValueError
        parts = urlsplit(project_url)
        port = parts.port
    except ValueError:
        raise SupabaseError("The Supabase project URL is invalid.") from None
    hostname = parts.hostname
    if (
        hostname is None
        or parts.username is not None
        or parts.password is not None
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
        or port == 0
        or "\\" in parts.netloc
    ):
        raise SupabaseError("Use the Supabase project origin without a path or credentials.")
    if parts.scheme != "https" and not (parts.scheme == "http" and _is_loopback(hostname)):
        raise SupabaseError("Use HTTPS for Supabase. HTTP is supported on loopback only.")
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


def _investigator_token(token: str) -> str:
    token = token.strip()
    if not _matches_role(token, "authenticated"):
        raise SupabaseError("Supply a signed-in investigator's access token.")
    return token


def _storage_segment(segment: str) -> str:
    if not segment or segment in {".", ".."} or "/" in segment or "\\" in segment:
        raise SupabaseError("A Storage path segment is invalid.")
    return quote(segment, safe="")


class _ProjectClient:
    def select(
        self, table: str, columns: str = "*", **filters: str
    ) -> list[dict[str, Any]]:
        if not _IDENTIFIER.fullmatch(table):
            raise SupabaseError("The Supabase table name is invalid.")
        query = urlencode([("select", columns), *filters.items()])
        rows = self._json(f"/rest/v1/{table}?{query}", f"read {table}")
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise SupabaseError(f"Supabase returned an invalid list of {table} rows.")
        return rows

    def download(self, bucket: str, path: str, *, max_bytes: int = 20 * 1024 * 1024) -> bytes:
        if max_bytes <= 0:
            raise SupabaseError("The maximum download size must be positive.")
        object_path = "/".join(_storage_segment(segment) for segment in path.split("/"))
        endpoint = f"/storage/v1/object/authenticated/{_storage_segment(bucket)}/{object_path}"
        return self._request(endpoint, "download a private attachment", max_bytes)

    def _json(
        self,
        endpoint: str,
        operation: str,
        *,
        limit: int = _JSON_LIMIT,
        body: bytes | None = None,
        authenticated: bool = True,
    ) -> Any:
        data = self._request(
            endpoint,
            operation,
            limit,
            body=body,
            authenticated=authenticated,
            accept="application/json",
        )
        try:
            return json.loads(data)
        except ValueError:
            raise SupabaseError(f"Supabase returned invalid JSON while trying to {operation}.") from None

    def _request(
        self,
        endpoint: str,
        operation: str,
        limit: int,
        *,
        body: bytes | None = None,
        authenticated: bool = True,
        accept: str = "*/*",
    ) -> bytes:
        headers = {"apikey": self._api_key, "Accept": accept}
        if authenticated:
            bearer = self._bearer()
            if bearer:
                headers["Authorization"] = f"Bearer {bearer}"
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(self._origin + endpoint, data=body, headers=headers)
        try:
            with self._opener.open(request, timeout=_REQUEST_TIMEOUT) as response:
                data = response.read(limit + 1)
        except HTTPError as error:
            status = error.code
            error.close()
            if 300 <= status < 400:
                detail = "Verify the configured project URL."
            elif operation == "sign in" and status in {400, 401, 403}:
                detail = "Check the project key and the investigator credentials."
            elif status == 401:
                detail = "Verify the project key and sign in again."
            elif status == 403:
                detail = "The investigator does not have access."
            elif status == 429:
                detail = "Retry after the Supabase rate limit clears."
            else:
                detail = ""
            message = f"Could not {operation}. Supabase returned HTTP {status}."
            raise SupabaseError(f"{message} {detail}".rstrip(), status=status) from None
        except (URLError, OSError, HTTPException):
            raise SupabaseError(f"Could not {operation}. Check the Supabase connection.") from None
        if len(data) > limit:
            raise SupabaseError(f"Could not {operation}. The response exceeds {limit} bytes.")
        return data


class SupabaseClient(_ProjectClient):
    """Fetch case data with a publishable key and an authenticated user JWT."""

    def __init__(
        self,
        project_url: str,
        publishable_key: str,
        access_token: str | None = None,
    ):
        self._origin = _project_origin(project_url)
        publishable_key = publishable_key.strip()
        is_publishable = (
            publishable_key.startswith("sb_publishable_")
            and len(publishable_key) > len("sb_publishable_")
            and bool(_HEADER_VALUE.fullmatch(publishable_key))
        )
        if not is_publishable and not _matches_role(publishable_key, "anon"):
            raise SupabaseError("Supply the project's publishable key or legacy anon key.")
        self._api_key = publishable_key
        self._access_token = _investigator_token(access_token) if access_token is not None else None
        self._opener = build_opener(_NoRedirects())

    def sign_in(self, email: str, password: str) -> None:
        self._access_token = None
        if not email.strip() or not password:
            raise SupabaseError("An investigator email address and password are required.")
        body = json.dumps({"email": email.strip(), "password": password}).encode("utf-8")
        response = self._json(
            "/auth/v1/token?grant_type=password",
            "sign in",
            limit=_TOKEN_LIMIT,
            body=body,
            authenticated=False,
        )
        token = response.get("access_token") if isinstance(response, dict) else None
        if not isinstance(token, str):
            raise SupabaseError("Supabase Auth did not return an investigator access token.")
        self._access_token = _investigator_token(token)


    def _bearer(self) -> str:
        if self._access_token is None:
            raise SupabaseError("Sign in as an investigator before reading a case.")
        return self._access_token


class SupabaseWorker(_ProjectClient):
    """Server-only access for processing a known claim and committing evidence."""

    def __init__(self, project_url: str, secret_key: str):
        self._origin = _project_origin(project_url)
        secret_key = secret_key.strip()
        is_secret = (secret_key.startswith("sb_secret_") and len(secret_key) > len("sb_secret_")
                     and bool(_HEADER_VALUE.fullmatch(secret_key)))
        self._legacy = _matches_role(secret_key, "service_role")
        if not is_secret and not self._legacy:
            raise SupabaseError("Set a server-only Supabase secret key for the evidence worker.")
        self._api_key = secret_key
        self._opener = build_opener(_NoRedirects())

    def _bearer(self) -> str | None:
        return self._api_key if self._legacy else None

    def publish_evidence(self, run: dict) -> None:
        result = self._json(
            "/rest/v1/rpc/publish_evidence_run", "save the evidence run",
            limit=_TOKEN_LIMIT,
            body=json.dumps({"p_claim_id": run["claim_uuid"], "p_run": run}, allow_nan=False).encode("utf-8"),
        )
        if result != run["run_id"]:
            raise SupabaseError("Supabase did not confirm the submitted evidence run.")
        run_rows = self.select("investigation_runs", "run_id,claim_id,issues", run_id=f"eq.{run['run_id']}")
        if run_rows != [{"run_id": run["run_id"], "claim_id": run["claim_uuid"], "issues": run["issues"]}]:
            raise SupabaseError("The stored evidence run could not be verified.")
        fields = tuple(run["evidence"][0])
        stored = self.select("evidence", ",".join(fields), run_id=f"eq.{run['run_id']}")
        records = {row["evidence_id"]: row for row in stored}
        if len(stored) != len(run["evidence"]) or any(
            records.get(item["evidence_id"]) != item for item in run["evidence"]
        ):
            raise SupabaseError("The stored observations do not match the validated evidence run.")
