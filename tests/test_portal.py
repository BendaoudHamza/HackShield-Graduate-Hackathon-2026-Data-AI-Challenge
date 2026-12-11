"""Portail de revue : pages, API, journal d'audit."""
import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from vericlaim.portal import app as portal  # noqa: E402


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    portal.USE_DENSE = False
    portal.REVIEWS_PATH = tmp_path_factory.mktemp("reviews") / "reviews.jsonl"
    portal.UPLOAD_DIR = tmp_path_factory.mktemp("uploads")
    return TestClient(portal.app)


def test_queue_lists_cases_review_first(client):
    html = client.get("/").text
    html = html[html.index("<main>"):]                            # la barre laterale liste aussi les dossiers
    assert all(c in html for c in ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
    assert html.index("CLM-SYN-002") < html.index("CLM-SYN-001")   # a revoir en premier


def test_claim_page_highlights_citations(client):
    html = client.get("/claims/CLM-SYN-003").text
    assert "Revue fraude" in html and "class='cited'" in html and "estimate_before_incident" in html


def test_review_is_logged(client):
    r = client.post("/claims/CLM-SYN-002/review", data={"action": "demander_pieces", "reviewer": "Gestionnaire A",
                                                         "comment": "Devis manquant"}, follow_redirects=False)
    assert r.status_code == 303
    assert "Devis manquant" in client.get("/claims/CLM-SYN-002").text
    assert portal.REVIEWS_PATH.exists()


def test_submit_new_claim(client):
    import json
    raw = json.loads(json.dumps(portal.STATE["CLM-SYN-001"]["raw"]))
    raw["claim_id"], raw["estimated_amount_eur"] = "CLM-DEMO-777", 8000
    r = client.post("/submit", data={"claim_json": json.dumps(raw)}, follow_redirects=False)
    assert r.status_code == 303
    d = client.get("/api/claims/CLM-DEMO-777").json()["decision"]
    assert d["route"] != "automatic"


def test_attachment_index_only(client):
    assert client.get("/claims/CLM-SYN-001/attachment/0").status_code == 200
    assert client.get("/claims/CLM-SYN-001/attachment/9").status_code == 404


def test_dashboard(client):
    assert client.get("/dashboard").status_code == 200


def test_dashboard_follows_results_expectations(client):
    html = client.get("/dashboard").text
    for section in ["Tests minimaux", "Décision et routage", "Fraude", "Extraction et preuves", "Exploitation", "Limites"]:
        assert section in html


@pytest.mark.parametrize("kind,route", [("supprimer", "human_review"), ("illisible", "human_review"),
                                        ("date", "automatic")])
def test_degraded_case_in_one_click(client, kind, route):
    r = client.post("/claims/CLM-SYN-001/degrade", data={"kind": kind}, follow_redirects=False)
    assert r.status_code == 303
    d = client.get(f"/api/claims/CLM-SYN-001-{kind}").json()["decision"]
    assert d["route"] == route and d["decision"] != "covered"      # jamais paye apres degradation
    assert client.get(f"/claims/CLM-SYN-001-{kind}").status_code == 200


def test_photo_upload_never_auto_pays_without_damage(client):
    import io
    import numpy as np
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray((np.random.default_rng(0).random((480, 640, 3)) * 255).astype("uint8")).save(buf, "JPEG")
    r = client.post("/tester/photo", data={"base": "CLM-SYN-001"},
                    files={"photo": ("test.jpg", buf.getvalue(), "image/jpeg")}, follow_redirects=False)
    assert r.status_code == 303
    cid = r.headers["location"].rsplit("/", 1)[-1]
    d = client.get(f"/api/claims/{cid}").json()["decision"]
    assert not (d["decision"] == "covered" and d["route"] == "automatic")
    assert client.get(f"/claims/{cid}/attachment/0").status_code == 200


def test_jury_page(client):
    html = client.get("/jury").text
    assert "Code à examiner" in html and "Questions de soutenance" in html
