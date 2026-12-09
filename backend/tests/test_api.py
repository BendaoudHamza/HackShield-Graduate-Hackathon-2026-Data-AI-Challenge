"""Tests d'intégration API FastAPI : auth, création, revue, stats, audit.

Base de données isolée (SQLite temporaire) pour ne pas polluer le dev.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "data" / "sample-claim"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    """Client de test : base SQLite isolée (par module) + dossiers seedés."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base, get_db
    from app.models_db import User
    from app.security import hash_password
    from app.config import settings as app_settings

    tmp = tmp_path_factory.mktemp("api")
    test_engine = create_engine(
        f"sqlite:///{tmp / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)

    session = TestSession()
    for username, role in (("admin", "admin"), ("ajusteur", "adjuster")):
        session.add(User(
            username=username,
            password_hash=hash_password(f"{username}-vericlaim"),
            role=role,
            display_name=username,
        ))
    session.commit()
    session.close()

    # Uploads isolés + seed des dossiers officiels sur la base de test
    old_upload_dir = app_settings.upload_dir
    app_settings.upload_dir = tmp / "uploads"
    app_settings.upload_dir.mkdir(parents=True, exist_ok=True)

    from app.seed import seed_claims

    seed_claims(TestSession())

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    from app.main import app

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    app_settings.upload_dir = old_upload_dir


def _login(client: TestClient, username: str = "admin") -> str:
    res = client.post("/api/auth/login",
                      json={"username": username,
                            "password": f"{username}-vericlaim"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class TestAuth:
    def test_login_valide(self, client):
        token = _login(client, "admin")
        assert len(token) > 40

    def test_login_invalide_401(self, client):
        res = client.post("/api/auth/login",
                          json={"username": "admin", "password": "mauvais"})
        assert res.status_code == 401

    def test_me(self, client):
        token = _login(client)
        res = client.get("/api/auth/me", headers=_headers(token))
        assert res.status_code == 200
        assert res.json()["username"] == "admin"

    def test_acces_sans_token_401(self, client):
        assert client.get("/api/claims").status_code == 401


class TestClaimsFlow:
    def test_creation_dossier_demo_complete(self, client):
        """Upload multipart complet : déclaration + 4 pièces → pipeline → décision."""
        token = _login(client)
        form = json.loads((SAMPLE_DIR / "claim.json").read_text("utf-8"))
        form["claim_id"] = "CLM-UPLOAD-001"  # id unique : le dossier démo est déjà seedé
        files = [
            ("form_file", ("claim.json", json.dumps(form).encode(),
                           "application/json")),
        ]
        for name in ("damage-left-side.svg", "damage-front-bumper.svg",
                     "damage-rear-view.svg", "repair-estimate.txt"):
            files.append(("attachments", (name, (SAMPLE_DIR / name).read_bytes(),
                                            "application/octet-stream")))
        res = client.post("/api/claims", headers=_headers(token), files=files)
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["claim"]["claim_id"] == "CLM-UPLOAD-001"
        assert data["claim"]["decision"] == "COVERED"
        assert data["result"]["decision"]["eligible_amount_eur"] == 1550
        assert data["claim"]["nb_documents"] == 5

    def _form_bytes(self, claim_id: str) -> bytes:
        return json.dumps({
            "claim_id": claim_id,
            "incident": {"date": "2026-11-17", "type": "collision",
                         "estimated_amount_eur": 1000},
            "policy": {"policy_id": "POL-X", "coverage": "collision_damage",
                       "deductible_eur": 300, "effective_from": "2026-01-01",
                       "effective_to": "2026-12-31"},
            "declared_at": "2026-11-18T09:00:00Z",
        }).encode()

    def test_format_interdit_415(self, client):
        token = _login(client)
        form = json.loads(json.dumps({
            "claim_id": "CLM-FMT-415",
            "incident": {"date": "2026-11-17", "type": "collision",
                         "estimated_amount_eur": 1000},
            "policy": {"policy_id": "POL-X", "coverage": "collision_damage",
                       "deductible_eur": 300, "effective_from": "2026-01-01",
                       "effective_to": "2026-12-31"},
            "declared_at": "2026-11-18T09:00:00Z",
        }).encode())
        files = [
            ("form_file", ("claim.json", json.dumps(form).encode(),
                           "application/json")),
            ("attachments", ("malware.exe", b"MZfakebinary",
                               "application/octet-stream")),
        ]
        res = client.post("/api/claims", headers=_headers(token), files=files)
        assert res.status_code == 415, res.text

    def test_declaration_invalide_422(self, client):
        token = _login(client)
        files = [("form_file", ("claim.json", b"{pas du json", "application/json"))]
        res = client.post("/api/claims", headers=_headers(token), files=files)
        assert res.status_code == 422

    def test_doublon_409(self, client):
        token = _login(client)
        files = [("form_file", ("claim.json", self._form_bytes("CLM-DBL-001"),
                                "application/json"))]
        assert client.post("/api/claims", headers=_headers(token), files=files).status_code == 200
        res = client.post("/api/claims", headers=_headers(token), files=files)
        assert res.status_code == 409

    def test_liste_et_filtres(self, client):
        token = _login(client)
        res = client.get("/api/claims", headers=_headers(token))
        assert res.status_code == 200
        res = client.get("/api/claims", headers=_headers(token),
                         params={"decision": "COVERED"})
        assert res.status_code == 200


class TestReview:
    def test_revue_approuve_et_historise(self, client):
        token = _login(client)
        # SYN-002 est en revue humaine après seed
        res = client.post("/api/claims/CLM-SYN-002/review",
                          headers=_headers(token),
                          json={"action": "approve_covered",
                                "comment": "Dossier vérifié par l'ajusteur, pièces cohérentes."})
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["decision"] == "COVERED"
        assert data["review_decision"] == "COVERED"
        assert data["status"] == "closed"

    def test_revue_sur_dossier_non_en_revue_409(self, client):
        token = _login(client)
        res = client.post("/api/claims/CLM-SYN-001/review",
                          headers=_headers(token),
                          json={"action": "approve_covered", "comment": "Test direct."})
        assert res.status_code == 409


class TestStatsAuditEvaluation:
    def test_stats(self, client):
        token = _login(client)
        res = client.get("/api/stats", headers=_headers(token))
        assert res.status_code == 200
        data = res.json()
        assert data["total_claims"] >= 5
        assert data["citation_validity_rate"] == 1.0

    def test_audit_journal(self, client):
        token = _login(client)
        res = client.get("/api/audit", headers=_headers(token),
                         params={"claim_id": "CLM-SYN-001"})
        assert res.status_code == 200
        events = res.json()["items"]
        assert any(e["event"] == "decision_produced" for e in events)

    def test_clauses_c01_a_c05(self, client):
        token = _login(client)
        res = client.get("/api/clauses", headers=_headers(token))
        assert res.status_code == 200
        ids = {c["clause_id"] for c in res.json()["items"]}
        assert {"C-01", "C-02", "C-03", "C-04", "C-05"} <= ids

    def test_evaluation_endpoint(self, client):
        token = _login(client)
        res = client.post("/api/evaluation/run", headers=_headers(token))
        assert res.status_code == 200
        data = res.json()
        assert data["summary"]["citation_validity_rate"] == 1.0
        res2 = client.get("/api/evaluation", headers=_headers(token))
        assert res2.json()["available"] is True
