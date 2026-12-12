"""Sign-in and roles, checked on the server: no session -> 401, the wrong role -> 403, and nothing the browser says
about its role counts.

Uses the vericlaim_test database; skipped when Postgres is not reachable.
"""

from __future__ import annotations

import pytest

from conftest import DEMO_PASSWORD, needs_postgres, sign_in, staff_headers

pytestmark = needs_postgres

STAFF_READS = ["/admin/claims", "/admin/claims/CLM-SYN-001", "/admin/policies", "/admin/contracts",
               "/admin/operations", "/claims/CLM-SYN-001", "/claims/CLM-SYN-001/evidences",
               "/claims/CLM-SYN-001/documents", "/admin/claims/CLM-SYN-001/decision", "/auth/me"]
ADMIN_ACTIONS = [("/admin/reset-demo", {}), ("/admin/claims/CLM-SYN-001/rerun", {"agent": "image"})]


@pytest.fixture()
def anonymous(loaded):
    """A client with no session at all (the loaded fixture's cookie is dropped)."""
    loaded.cookies.clear()
    return loaded


@pytest.mark.parametrize("path", STAFF_READS)
def test_staff_routes_need_a_session(anonymous, path):
    """Without signing in, every staff read is refused with 401, and no claim data comes back."""
    answer = anonymous.get(path)
    assert answer.status_code == 401
    assert "CLM-SYN" not in answer.text


@pytest.mark.parametrize("path", ["/admin/claims", "/claims/CLM-SYN-001/evidences"])
def test_the_old_role_header_gives_nothing(anonymous, path):
    """The header the workspace used to send (and localStorage held) is ignored: still 401."""
    assert anonymous.get(path, headers={"X-VeriClaim-Role": "admin"}).status_code == 401


def test_a_made_up_or_ended_session_is_refused(anonymous):
    """A random token, or a cookie with a random value, is not a session."""
    assert anonymous.get("/admin/claims", headers={"Authorization": "Bearer not-a-session"}).status_code == 401
    anonymous.cookies.set("vericlaim_session", "made-up")
    assert anonymous.get("/admin/claims").status_code == 401


def test_a_wrong_password_is_refused_with_the_same_message(anonymous):
    """Wrong password and unknown user give the same answer, so names cannot be guessed."""
    wrong = anonymous.post("/auth/login", json={"username": "admin", "password": "nope"})
    unknown = anonymous.post("/auth/login", json={"username": "nobody", "password": DEMO_PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_signing_in_sets_an_httponly_cookie_and_me_answers(anonymous):
    """The session cookie cannot be read by page scripts; /auth/me gives the role from the database."""
    answer = anonymous.post("/auth/login", json={"username": "Handler", "password": DEMO_PASSWORD})
    assert answer.status_code == 200
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    me = anonymous.get("/auth/me").json()
    assert me == {"username": "handler", "name": "Claire Martin", "role": "claims_handler"}


def test_signing_out_ends_the_session_on_the_server(anonymous):
    """After logout the same token no longer works, even if it was copied."""
    headers = sign_in(anonymous, "analyst")
    assert anonymous.post("/auth/logout").status_code == 204
    assert anonymous.get("/admin/claims", headers=headers).status_code == 401


@pytest.mark.parametrize("username", ["handler", "analyst"])
@pytest.mark.parametrize(("path", "params"), ADMIN_ACTIONS)
def test_only_admin_changes_data(loaded, username, path, params):
    """The claims handler and the fraud analyst can read, but every action is refused with 403."""
    headers = staff_headers(loaded, username)
    assert loaded.get("/admin/claims", headers=headers).status_code == 200
    answer = loaded.post(path, params=params, headers={**headers, "X-VeriClaim-Role": "admin"})
    assert answer.status_code == 403


def test_a_cookie_request_from_another_site_cannot_change_data(loaded):
    """Cross-site request forgery: an admin's cookie sent by a page of another origin is refused."""
    answer = loaded.post("/admin/reset-demo", headers={"Origin": "https://evil.example"})
    assert answer.status_code == 403
    assert loaded.get("/admin/claims", headers={"Origin": "https://evil.example"}).status_code == 200  # reads are fine


def test_passwords_are_stored_hashed():
    """The stored value is a salted scrypt hash, and two hashes of the same password differ."""
    from vericlaim.auth import check_password, hash_password

    first, second = hash_password("secret"), hash_password("secret")
    assert first.startswith("scrypt$") and "secret" not in first
    assert first != second
    assert check_password("secret", first) and not check_password("Secret", first)
