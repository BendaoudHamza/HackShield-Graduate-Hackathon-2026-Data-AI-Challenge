"""Tests de l'API HTTP."""

from fastapi.testclient import TestClient

from api.main import app
from vericlaim.pipeline import ROOT

SAMPLE_DIR = ROOT / "data" / "sample-claim"

client = TestClient(app)


def test_health():
    reponse = client.get("/api/health")
    assert reponse.status_code == 200
    assert reponse.json() == {"status": "ok"}


def test_liste_des_cas():
    reponse = client.get("/api/cases")
    assert reponse.status_code == 200
    cas = reponse.json()
    assert len(cas) == 4
    assert {c["claim_id"] for c in cas} == {f"CLM-SYN-00{i}" for i in range(1, 5)}
    assert set(cas[0]) == {"claim_id", "incident_type", "description", "estimated_amount_eur"}


def test_analyse_cas_001():
    reponse = client.post("/api/cases/CLM-SYN-001/analyze")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["decision"]["decision"] == "covered"
    assert corps["evidence_store"]["claim_id"] == "CLM-SYN-001"


def test_cas_inconnu():
    reponse = client.post("/api/cases/CLM-INCONNU/analyze")
    assert reponse.status_code == 404


def test_upload_dossier():
    image = (SAMPLE_DIR / "damage-left-side.svg").read_bytes()
    devis = (SAMPLE_DIR / "repair-estimate.txt").read_bytes()
    reponse = client.post(
        "/api/analyze",
        data={
            "claim_id": "CLM-UPLOAD-001",
            "policy_id": "POL-SYN-AUTO-001",
            "incident_date": "2026-11-17",
            "incident_type": "collision",
            "description": "Choc lateral en stationnement.",
            "estimated_amount_eur": "1850",
        },
        files=[
            ("files", ("damage-left-side.svg", image, "image/svg+xml")),
            ("files", ("repair-estimate.txt", devis, "text/plain")),
        ],
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["decision"]["claim_id"] == "CLM-UPLOAD-001"
    ids = {e["evidence_id"] for e in corps["evidence_store"]["evidences"]}
    assert "ev-img-damage-left-side" in ids
    assert "ev-pdf-estimate-amount" in ids
