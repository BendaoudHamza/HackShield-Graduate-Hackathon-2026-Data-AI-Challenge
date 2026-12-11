"""Document reading with the real model (NuExtract3 in Ollama), checked against documents whose answers are known.

These tests are skipped when Ollama or the model is not available. They take about 2 minutes on the RTX 4050.
Run only them:   uv run pytest -m model        Skip them:   uv run pytest -m "not model"
"""

from __future__ import annotations

import json

import httpx
import pytest

from conftest import REPO, sign_in
from vericlaim.config import get_settings
from vericlaim.doc_eval import evaluate, score_case, summary
from vericlaim.doc_testset import build_cases
from vericlaim.documents import OllamaClient, extract_document

EXPERT_PDF = REPO / "data" / "test-documents" / "expert-report-casablanca.pdf"
EXPERT_TRUTH = json.loads(EXPERT_PDF.with_suffix(".truth.json").read_text(encoding="utf-8"))
KEY_FIELDS = ("document_type", "document_date", "total_excl_tax", "vat", "total_incl_tax", "currency")


def _model_ready() -> bool:
    """True when Ollama answers and the document model is pulled."""
    settings = get_settings()
    try:
        tags = httpx.get(f"{settings.ollama_url}/api/tags", timeout=3).json()
    except (httpx.HTTPError, ValueError):
        return False
    return any(m.get("name") == settings.document_model for m in tags.get("models", []))


pytestmark = [pytest.mark.model,
              pytest.mark.skipif(not _model_ready(), reason="Ollama or the document model is not available")]


@pytest.fixture(scope="module")
def client():
    return OllamaClient(get_settings())


def test_expert_report_every_field(client):
    """Your PDF: every value written in it (its own 'ground truth' section) is read correctly."""
    result = extract_document(EXPERT_PDF.name, "pdf", EXPERT_PDF.read_bytes(), client, get_settings())
    assert result.status == "ok", result.error
    scores = score_case(EXPERT_TRUTH, result)
    wrong = {name: s for name, s in scores.items() if s["outcome"] != "correct"}
    assert wrong == {}
    assert result.rules_agree is True and result.confidence >= 0.95
    assert [c.name for c in result.checks if c.ok is False] == []


def test_generated_documents(client):
    """Clean PDFs, scans without text, a phone photo, 2 pages, a constat, missing fields: the money, the dates
    and the currency are always right, nothing is invented, and at least 97% of all fields are correct.
    """
    report = evaluate(build_cases(seed=2026), client, get_settings())
    total = summary(report)
    # Every field that is not correct, named, so a failure says exactly what went wrong.
    bad = [f"{e['case']}.{name}: {s['outcome']} (truth {s['truth']!r}, got {s['value']!r})"
           for e in report for name, s in e["scores"].items() if s["outcome"] != "correct"]
    failed = [f"{e['case']}: {e['error']}" for e in report if e["status"] != "ok"]
    assert failed == []
    assert [b for b in bad if "invented" in b] == []
    assert [b for b in bad if b.split(".")[1].split(":")[0] in KEY_FIELDS] == []
    assert total["outcomes"]["correct"] / total["fields_scored"] >= 0.97, bad


def test_claim_from_the_portal_is_stored_correctly_in_postgres(tmp_path, monkeypatch):
    """The whole path: send a claim with your PDF and a scanned invoice through the API, read its documents with
    the real model, then read Postgres with SQL and compare every column with the truth.
    """
    from fastapi.testclient import TestClient

    from conftest import _test_db_ready
    from conftest import query as _query
    from vericlaim.api import app
    from vericlaim.db import init_db, new_session
    from vericlaim.documents import extract_claim

    if not _test_db_ready():
        pytest.skip("Postgres not reachable")
    settings = get_settings()
    monkeypatch.setattr(type(settings), "uploads_dir", property(lambda self: tmp_path / "uploads"))
    init_db(reset=True)
    scan = next(c for c in build_cases(seed=99) if c.name == "en-invoice-scan")
    form = {"policy_id": "POL-SYN-AUTO-001", "contact_email": "claimant@example.com",
            "incident_date": "2026-12-09", "incident_type": "collision",
            "description": "Collision frontale côté avant gauche.", "estimated_amount_eur": "5928"}
    with TestClient(app) as api:
        sign_in(api, "admin")
        claim_id = api.post("/claims", data=form, files={
            "repair_estimate": ("rapport.pdf", EXPERT_PDF.read_bytes(), "application/pdf"),
            "garage_invoice": ("scan.pdf", scan.content, "application/pdf"),
        }).json()["claim_id"]
        with new_session() as session:
            extract_claim(session, claim_id, OllamaClient(settings), settings)
        api_docs = {d["path"].rsplit("/", 1)[-1]: d for d in api.get(f"/claims/{claim_id}/documents").json()}

    rows = _query(f"""select path, document_type, document_date, reference, vehicle_plate, damage_zone,
                             total_excl_tax, vat, total_incl_tax, currency, status, confidence, declared_type,
                             (select array_agg(c->>'name') from jsonb_array_elements(checks) c
                              where c->>'ok' = 'false') as failed_checks
                      from document_extractions where claim_id = '{claim_id}' order by path""")
    stored = {r[0].rsplit("/", 1)[-1]: r for r in rows}
    assert set(stored) == {"garage_invoice.pdf", "repair_estimate.pdf"}

    report = stored["repair_estimate.pdf"]
    assert (report.document_type, str(report.document_date), report.reference, report.vehicle_plate) == (
        "expert_report", "2026-12-10", "TEST-MA-0001", None)
    assert report.declared_type == "repair_estimate" and report.failed_checks is None  # a report is accepted there
    assert (float(report.total_excl_tax), float(report.vat), float(report.total_incl_tax), report.currency) == (
        4940.0, 988.0, 5928.0, "MAD")

    invoice, truth = stored["garage_invoice.pdf"], scan.truth
    assert (str(invoice.document_date), invoice.reference, invoice.vehicle_plate) == (
        truth["document_date"], truth["reference"], truth["vehicle_plate"])
    # The model sometimes reads this scanned invoice as an estimate (a rare, random flip). It must then be flagged.
    assert invoice.declared_type == "invoice"
    assert invoice.document_type == "invoice" or "type_matches_declared" in (invoice.failed_checks or [])
    assert (float(invoice.total_excl_tax), float(invoice.vat), float(invoice.total_incl_tax), invoice.currency) == (
        truth["total_excl_tax"], truth["vat"], truth["total_incl_tax"], truth["currency"])
    assert all(r.status == "ok" for r in rows)
    # EvidenceStore records with the exact place of each fact: the report's total is on page 2, its date on page 1;
    # the scanned invoice has one page and no text, so it is cited as page 1.
    refs = dict(_query(f"select evidence_id, source_ref from evidences where claim_id = '{claim_id}'"))
    folder = f"data/uploads/{claim_id}"
    assert refs["ev-pdf-expert-report-amount"] == f"{folder}/repair_estimate.pdf#page=2"
    assert refs["ev-pdf-expert-report-date"] == f"{folder}/repair_estimate.pdf#page=1"
    assert refs["ev-pdf-expert-report-zone"].startswith(f"{folder}/repair_estimate.pdf#page=")
    invoice_ids = [k for k in refs if k.startswith(("ev-pdf-invoice-", "ev-pdf-estimate-"))]
    assert invoice_ids and all(refs[k] == f"{folder}/garage_invoice.pdf#page=1" for k in invoice_ids)
    # The API shows the same values as the table.
    assert api_docs["repair_estimate.pdf"]["total_incl_tax"] == 5928.0
    assert api_docs["garage_invoice.pdf"]["reference"] == truth["reference"]
