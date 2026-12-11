"""With the login turned off (the default for now), the workspace sends only a role: no password, no session.

The roles still decide on the server what each person may do. Uses the vericlaim_test database.
"""

from __future__ import annotations

import pytest

from conftest import needs_postgres
from vericlaim.config import get_settings

pytestmark = needs_postgres


@pytest.fixture()
def no_login(loaded, monkeypatch):
    monkeypatch.setattr(get_settings(), "require_login", False)
    loaded.cookies.clear()
    loaded.headers.pop("authorization", None)
    return loaded


def test_the_portal_is_told_no_password_is_needed(no_login):
    assert no_login.get("/auth/mode").json() == {"login_required": False}


def test_a_role_is_enough_to_read(no_login):
    me = no_login.get("/auth/me", headers={"X-Role": "claims_handler"})
    assert me.json() == {"username": "handler", "name": "Claire Martin", "role": "claims_handler"}
    assert no_login.get("/admin/claims", headers={"X-Role": "fraud_analyst"}).status_code == 200


def test_the_role_cookie_works_for_images_and_links(no_login):
    no_login.cookies.set("vericlaim_role", "admin")
    assert no_login.get("/auth/me").json()["role"] == "admin"
    no_login.cookies.clear()


def test_without_a_known_role_nothing_is_served(no_login):
    assert no_login.get("/admin/claims").json() == {"detail": "choose a role first"}
    assert no_login.get("/admin/claims", headers={"X-Role": "boss"}).status_code == 401


def test_the_roles_still_decide_what_can_be_changed(no_login):
    handler = no_login.post("/admin/reset-demo", headers={"X-Role": "claims_handler"})
    assert (handler.status_code, handler.json()["detail"]) == (403, "only the admin role can do this")
    assert no_login.post("/admin/policies", headers={"X-Role": "fraud_analyst"}, json={}).status_code == 403
