"""API integration: captcha, upload validation, security headers, reviewer auth."""
import io

import pytest
from fastapi.testclient import TestClient

from vericlaim.storage import CaseStore
from web.app import create_app

from conftest import FakeClassifier


@pytest.fixture
def client(tmp_path):
    from vericlaim.pipeline import Pipeline
    from vericlaim.vision import DamageAnalyzer
    cs = CaseStore(tmp_path / "api.db")
    app = create_app(pipeline=Pipeline(classifier=FakeClassifier(), analyzer=DamageAnalyzer(), case_store=cs),
                     case_store=cs, upload_dir=tmp_path / "up", captcha_secret=b"test")
    app.state.reviewer_token = "rev-token"
    return TestClient(app), app


def captcha(app):
    c = app.state.captcha.new()
    return c["token"], c["_answer"]


def form(tok, ans, **kw):
    d = {"captcha_token": tok, "captcha_answer": ans, "policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-17",
         "incident_type": "collision", "description": "Lateral impact while parking.", "declared_amount": "1850"}
    d.update(kw)
    return d


def test_security_headers(client):
    c, _ = client
    h = c.get("/api/policies").headers
    assert h["x-frame-options"] == "DENY" and "script-src 'self'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"


def test_captcha_endpoint_hides_answer(client):
    c, _ = client
    j = c.get("/api/captcha").json()
    assert "token" in j and "_answer" not in j and j["image"].startswith("data:image/png")


def test_claim_requires_valid_captcha(client):
    c, _ = client
    r = c.post("/api/claims", data=form("bad.1.x", "AAAAA"))
    assert r.status_code == 400 and "CAPTCHA" in r.json()["detail"]


def test_captcha_single_use(client):
    c, app = client
    tok, ans = captcha(app)
    est = ("devis.txt", (open("data/sample-claim/repair-estimate.txt", "rb").read()), "text/plain")
    r1 = c.post("/api/claims", data=form(tok, ans), files={"estimate": est})
    assert r1.status_code == 200
    r2 = c.post("/api/claims", data=form(tok, ans), files={"estimate": est})
    assert r2.status_code == 400


def test_claim_without_photo_goes_to_review(client):
    c, app = client
    tok, ans = captcha(app)
    est = ("devis.txt", open("data/sample-claim/repair-estimate.txt", "rb").read(), "text/plain")
    j = c.post("/api/claims", data=form(tok, ans), files={"estimate": est}).json()
    assert j["decision"]["route"] == "human_review" and "C-03" in j["decision"]["citations"]


def test_rejects_disguised_file(client):
    c, app = client
    tok, ans = captcha(app)
    r = c.post("/api/claims", data=form(tok, ans), files={"photo_front": ("car.jpg", b"MZ\x90\x00evil", "image/jpeg")})
    assert r.status_code == 400 and "contenu" in r.json()["detail"]


def test_rejects_bad_extension(client):
    c, _ = client
    r = c.post("/api/documents/classify", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400


def test_reviewer_auth_and_review(client):
    c, app = client
    assert c.get("/api/review/queue").status_code == 401
    c.post("/api/demo/CLM-SYN-002")
    q = c.get("/api/review/queue", headers={"X-Reviewer-Token": "rev-token"}).json()
    assert any(x["claim_id"] == "CLM-SYN-002" for x in q)
    r = c.post("/api/review/CLM-SYN-002", data={"action": "request_documents", "note": "devis manquant"},
               headers={"X-Reviewer-Token": "rev-token"})
    assert r.status_code == 200 and r.json()["reviews"][0]["action"] == "request_documents"
    assert r.json()["result"]["decision"]["route"] == "human_review"  # machine output kept


def test_demo_perturbation(client):
    c, _ = client
    j = c.post("/api/demo/CLM-SYN-001?perturbation=unreadable_pdf").json()
    assert j["decision"]["route"] == "human_review"


def test_rate_limit(client):
    c, _ = client
    codes = [c.get("/api/captcha").status_code for _ in range(35)]
    assert 429 in codes


def test_dossier_database_keeps_files_pdf_and_lists(client):
    c, app = client
    tok, ans = captcha(app)
    est_bytes = open("data/sample-claim/repair-estimate.txt", "rb").read()
    j = c.post("/api/claims", data=form(tok, ans), files={"estimate": ("devis.txt", est_bytes, "text/plain")}).json()
    cid = j["claim_id"]
    assert c.get("/api/dossiers").status_code == 401  # personal pieces: reviewer token required
    h = {"X-Reviewer-Token": "rev-token"}
    lst = c.get("/api/dossiers", headers=h).json()
    row = next(d for d in lst["dossiers"] if d["claim_id"] == cid)
    assert row["n_files"] == 1 and row["has_report"] and row["policy_id"] == "POL-SYN-AUTO-001"
    assert row["declared_amount"] == 1850
    d = c.get(f"/api/dossiers/{cid}", headers=h).json()
    assert d["dossier"]["decision"]["route"] == "human_review" and d["input"]["policy_id"] == "POL-SYN-AUTO-001"
    assert "attachments" not in d["input"]  # no server paths leaked
    f = d["files"][0]
    assert f["role"] == "repair_estimate" and f["stored"]
    got = c.get(f"/api/dossiers/{cid}/files/{f['id']}", headers=h)
    assert got.status_code == 200 and got.content == est_bytes
    pdf = c.get(f"/api/claims/{cid}/report.pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert c.get("/api/dossiers?q=POL-SYN", headers=h).json()["dossiers"]


def test_reused_photo_between_two_web_dossiers_goes_to_fraud_review(client):
    import numpy as np
    from PIL import Image
    c, app = client
    rng = np.random.default_rng(3)
    img = Image.fromarray((rng.random((300, 400, 3)) * 255).astype("uint8"))
    b1, b2 = io.BytesIO(), io.BytesIO()
    img.save(b1, "JPEG", quality=92)
    img.resize((320, 240)).save(b2, "JPEG", quality=70)  # same picture, resized + re-compressed
    est = ("devis.txt", open("data/sample-claim/repair-estimate.txt", "rb").read(), "text/plain")
    tok, ans = captcha(app)
    j1 = c.post("/api/claims", data=form(tok, ans), files={"photo_front": ("a.jpg", b1.getvalue(), "image/jpeg"),
                                                           "estimate": est}).json()
    assert not j1["reused_photos"]
    tok, ans = captcha(app)
    j2 = c.post("/api/claims", data=form(tok, ans, incident_date="2026-11-21"),
                files={"photo_front": ("b.jpg", b2.getvalue(), "image/jpeg"),
                                                           "estimate": est}).json()
    m = j2["reused_photos"][0]
    assert m["other_claim"] == j1["claim_id"] and not m["exact"]
    assert j2["decision"]["route"] != "automatic"  # here: no vision model -> C-03 first; with models -> fraud review
    assert any(f["code"] == "photo_reused" for f in j2["evidence_store"]["findings"])
    assert any(s["code"] == "photo_reused" for s in j2["fraud_detail"]["signals"])
    d = c.get("/api/dashboard", headers={"X-Reviewer-Token": "rev-token"}).json()
    assert d["total"] == 2 and d["reused_photo_dossiers"] == 1



def test_same_accident_resubmission_is_not_a_fraud_signal(client):
    import numpy as np
    from PIL import Image
    c, app = client
    b = io.BytesIO()
    Image.fromarray((np.random.default_rng(9).random((300, 400, 3)) * 255).astype("uint8")).save(b, "JPEG")
    est = ("devis.txt", open("data/sample-claim/repair-estimate.txt", "rb").read(), "text/plain")
    out = []
    for _ in range(2):  # same policy + same accident date, twice
        tok, ans = captcha(app)
        out.append(c.post("/api/claims", data=form(tok, ans), files={"photo_front": ("c.jpg", b.getvalue(), "image/jpeg"),
                                                                     "estimate": est}).json())
    assert out[1]["reused_photos"][0]["same_accident"]
    assert not any(f["code"] == "photo_reused" for f in out[1]["evidence_store"]["findings"])
