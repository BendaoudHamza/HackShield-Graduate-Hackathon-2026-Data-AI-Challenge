from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from claimshield.api import app
from claimshield.pipeline import worker
from claimshield.portal.auth import NewAccount, create
from test_pipeline import stack as stack


def test_browser_roles_and_claim_lifecycle(stack):
    _, bind = stack
    root = "/portal-api"
    password = "isolated-test-password"

    def client():
        return TestClient(app, headers={"x-portal-request": "1"})

    def login(c, name):
        return c.post(root + "/login", json={"identifier": name, "password": password})

    def add(c, name, role):
        return c.post(
            root + "/accounts",
            json={
                "username": name,
                "email": name + "@example.test",
                "role": role,
                "password": password,
            },
        )

    with Session(bind) as db:
        create(
            db,
            NewAccount(
                username="manager",
                email="manager@example.test",
                role="admin",
                password=password,
            ),
            "test",
        )
    admin, staff, owner, other = client(), client(), client(), client()
    assert admin.get(root + "/dashboard").status_code == 401
    assert (
        TestClient(app)
        .post(root + "/login", json={"identifier": "manager", "password": password})
        .status_code
        == 403
    )
    assert login(admin, "manager@example.test").status_code == 200
    assert add(admin, "staff", "investigator").status_code == 201
    assert login(staff, "staff").status_code == 200
    assert add(staff, "owner", "customer").status_code == 201
    assert add(staff, "escalation", "admin").status_code == 403
    assert add(admin, "other", "customer").status_code == 201
    assert login(owner, "owner").status_code == login(other, "other").status_code == 200
    assert owner.get(root + "/evaluation").status_code == 403
    res = owner.post(
        root + "/claims",
        data={
            "policy_id": "TEST",
            "incident_date": "2026-01-01",
            "incident_type": "collision",
            "description": "Vehicle impact",
        },
    )
    res.raise_for_status()
    cid = res.json()["id"]
    base = root + "/claims/" + cid
    assert other.get(base).status_code == 404
    assert other.get(base + "/letter").status_code == 404
    assert owner.get(base + "/report").status_code == 403
    assert staff.get(root + "/dashboard").json()["claims"][0]["id"] == cid
    assert worker.run_one(bind)
    detail = staff.get(base).raise_for_status().json()
    assert detail["evidence"] and detail["decision"] and detail["graph"]
    assert staff.post(root + "/staff/claims", json={}).status_code == 403
    advanced = root + "/staff/claims/" + cid
    for resource in (
        "evidence",
        "history",
        "history/1/evidence",
        "letter",
        "events",
        "audit",
        "chat",
        "fraud",
        "review",
        "graph",
    ):
        assert staff.get(advanced + "/" + resource).status_code == 200
        assert owner.get(advanced + "/" + resource).status_code == 403
    assert staff.get(root + "/analytics", params={"claim_id": cid}).status_code == 200
    public = owner.get(base).raise_for_status().json()
    assert {"evidence", "decision", "signals", "graph", "attachments"}.isdisjoint(
        public
    )
    asset = detail["attachments"][0]["id"]
    assert staff.get(base + "/assets/" + asset).status_code == 200
    assert owner.get(base + "/assets/" + asset).status_code == 403
    assert staff.get(base + "/report").content.startswith(b"%PDF")
    assert owner.get(base + "/letter").status_code == 200
    assert (
        staff.post(base + "/chat", json={"question": "What is missing?"}).status_code
        == 200
    )
    review = {
        "expected_version": detail["version"],
        "action": "request_evidence",
        "justification": "Verify the repair amount.",
        "citations": [detail["evidence"][0]["evidence_id"]],
        "requested_fields": ["repair_amount_eur"],
    }
    assert owner.post(base + "/review", json=review).status_code == 403
    assert staff.post(base + "/review", json=review).status_code == 200
    data = owner.get(base).json()
    assert data["requested"] == ["repair_amount_eur"]
    assert (
        owner.post(
            base + "/documents",
            data={"expected_version": data["version"]},
            files={"files": ("estimate.txt", b"Estimate total: EUR 150", "text/plain")},
        ).status_code
        == 200
    )
    assert worker.run_one(bind)
    assert (
        admin.put(
            base + "/assignment", json={"customer": "owner", "investigator": None}
        ).status_code
        == 200
    )
    assert staff.get(advanced + "/history").status_code == 404
    assert staff.get(root + "/analytics", params={"claim_id": cid}).status_code == 404
    assert (
        staff.get(base).status_code == 404
        and not staff.get(root + "/dashboard").json()["claims"]
    )
    assert (
        admin.patch(
            root + "/accounts/owner", json={"password": "different-test-password"}
        ).status_code
        == 200
    )
    assert (
        owner.get(root + "/dashboard").status_code == 401
        and login(owner, "owner").status_code == 401
    )
    assert (
        admin.patch(root + "/accounts/staff", json={"active": False}).status_code == 200
    )
    assert staff.get(root + "/dashboard").status_code == 401
    assert admin.get(root + "/evaluation").json()[0]["cases"] > 0
    assert (
        admin.post(root + "/logout").status_code == 200
        and admin.get(root + "/me").status_code == 401
    )
