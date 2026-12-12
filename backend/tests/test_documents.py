"""Document reading without the real model: a fake model gives fixed answers, so these tests check our own code
(cleaning, checks, confidence, what is written in Postgres) quickly and on any machine.
"""

from __future__ import annotations

from datetime import date

import pytest

from conftest import DATASET, TODAY, estimate_pdf, photo, sign_in
from vericlaim.config import get_settings
from vericlaim.documents import (
    Check,
    ExtractionError,
    clean_fields,
    confidence_score,
    extract_document,
    is_document,
    run_checks,
)

# What the real model answered for the expert report (data/test-documents/expert-report-casablanca.pdf).
EXPERT_ANSWER = {
    "document_type": "expert_report", "document_date": "2026-12-10", "incident_date": "2026-12-09",
    "reference": "TEST-MA-0001", "issuer": None, "location": "Casablanca - Maroc (fictif)",
    "vehicle": {"make_model": "Dacia Dokker", "plate": "MASQUÉE / NON FOURNIE"},
    "third_party": {"plate": None, "insurer": None},
    "damage_zone": "avant gauche",
    "damaged_parts": ["pare-chocs avant", "optique avant gauche", "aile avant gauche", "capot"],
    "line_items": [{"label": "Pare-chocs avant", "amount_excl_tax": 1800}, {"label": "Optique avant gauche",
                   "amount_excl_tax": 1350}, {"label": "Agrafes et supports", "amount_excl_tax": 250},
                   {"label": "Aile avant gauche", "amount_excl_tax": 640}, {"label": "Main-d'œuvre peinture",
                   "amount_excl_tax": 400}, {"label": "Ingrédients peinture", "amount_excl_tax": 500}],
    "total_excl_tax": 4940, "vat": "988,00 MAD", "total_incl_tax": 5928, "currency": "MAD",
}


class FakeModel:
    """Stands in for NuExtract3: returns a fixed answer (or raises) and counts the calls."""

    model = "fake-model"

    def __init__(self, answer=None, error: Exception | None = None):
        self.answer = answer if answer is not None else EXPERT_ANSWER
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def extract(self, text, images):
        """Record what was sent (text, number of images) and answer."""
        self.calls.append((text, len(images)))
        if self.error:
            raise self.error
        return dict(self.answer)


# --------------------------------------------------------------------------- cleaning the answer


def test_clean_fields_keeps_good_values_and_drops_placeholders():
    """The plate 'MASQUÉE / NON FOURNIE' is not a plate; the VAT copied as text becomes a number."""
    fields, problems = clean_fields(EXPERT_ANSWER)
    assert problems == []
    assert fields.vehicle_plate is None
    assert fields.vat == 988.0
    assert (fields.total_excl_tax, fields.total_incl_tax, fields.currency) == (4940.0, 5928.0, "MAD")
    assert fields.document_date == date(2026, 12, 10)
    assert len(fields.line_items) == 6


def test_clean_fields_drops_only_the_bad_values():
    """A wrong value becomes null and is named in a failed check; the other fields are kept."""
    fields, problems = clean_fields({
        "document_type": "receipt",  # not one of the 5 types
        "document_date": "18/11/2026",  # day/month/year is accepted
        "incident_date": "not a date",
        "total_incl_tax": -50,  # an amount cannot be negative
        "total_excl_tax": "1 850,00",
        "currency": "eur",
        "vehicle": {"plate": "AB-123-CD"},
        "line_items": [{"label": "", "amount_excl_tax": 3}, {"label": "Paint", "amount_excl_tax": "120"}],
    })
    assert fields.document_date == date(2026, 11, 18)
    assert fields.total_excl_tax == 1850.0 and fields.currency == "EUR" and fields.vehicle_plate == "AB-123-CD"
    assert fields.document_type is None and fields.incident_date is None and fields.total_incl_tax is None
    assert {c.name for c in problems} == {"type:document_type", "type:incident_date", "type:total_incl_tax"}
    assert [(i.label, i.amount_excl_tax) for i in fields.line_items] == [("Paint", 120.0)]


# --------------------------------------------------------------------------- checks and confidence


def test_checks_on_a_correct_answer():
    """Totals add up, lines add up, dates are plausible, and the rules reader agrees."""
    fields, _ = clean_fields(EXPERT_ANSWER)
    checks, agree = run_checks(fields, "TOTAL ESTIMATIF TTC 5 928,00 MAD\nDate d'expertise 10/12/2026", TODAY)
    assert agree is True
    assert all(c.ok is not False for c in checks), checks
    assert confidence_score(checks, agree) == 0.99


def test_checks_catch_a_misread():
    """A misread total (5 982 instead of 5 928) breaks the totals and disagrees with the rules reader."""
    fields, _ = clean_fields({**EXPERT_ANSWER, "total_incl_tax": 5982, "document_date": "2020-01-13"})
    checks, agree = run_checks(fields, "TOTAL ESTIMATIF TTC 5 928,00 MAD", TODAY)
    failed = {c.name for c in checks if c.ok is False}
    assert {"totals_add_up", "rules_agree_amount", "document_date_plausible"} <= failed
    assert agree is False
    assert confidence_score(checks, agree) < 0.3


def test_no_second_opinion_on_a_scan():
    """A scan has no text, so the rules reader cannot compare: rules_agree stays None and confidence is lower."""
    fields, _ = clean_fields(EXPERT_ANSWER)
    checks, agree = run_checks(fields, "", TODAY)
    assert agree is None
    assert confidence_score(checks, agree) == 0.75


def test_future_date_is_flagged():
    fields, _ = clean_fields({"document_date": "2027-03-01"})
    checks, _ = run_checks(fields, "", TODAY)
    assert [c for c in checks if c.name == "document_date_plausible"][0].ok is False


def test_confidence_rules():
    """Base 0.7, +0.25 rules agree, -0.4 rules differ, +0.05 totals add up, -0.15 per other failed check."""
    assert confidence_score([], None) == 0.7
    assert confidence_score([Check(name="totals_add_up", ok=True, detail="")], True) == 0.99
    assert confidence_score([Check(name="line_items_add_up", ok=False, detail="")], False) == 0.15


# --------------------------------------------------------------------------- one document


@pytest.mark.parametrize(("path", "kind", "expected"), [
    ("data/uploads/X/repair_estimate.pdf", "pdf", True),
    ("data/sample-claim/repair-estimate.txt", "text", True),
    ("data/uploads/X/repair_estimate.jpg", "photo", True),  # a phone photo of the estimate
    ("data/uploads/X/damage_closeup.jpg", "photo", False),  # a damage photo is for the image model
    ("data/sample-claim/damage-left-side.svg", "svg", False),
    ("data/uploads/X/voice_statement.webm", "audio", False),
])
def test_is_document(path, kind, expected):
    assert is_document(path, kind) is expected


def test_how_each_kind_of_file_is_sent_to_the_model():
    """Text files go as text; PDF pages and photos go as images (the PDF text is only for the rules reader)."""
    settings = get_settings()
    fake = FakeModel()
    text = (DATASET.parent / "sample-claim" / "repair-estimate.txt").read_bytes()
    assert extract_document("a.txt", "text", text, fake, settings).input_kind == "text"
    pdf_result = extract_document("devis.pdf", "pdf", estimate_pdf(), fake, settings)
    assert (pdf_result.input_kind, pdf_result.pages) == ("pdf_pages", 1)
    assert extract_document("repair_estimate.jpg", "photo", photo(), fake, settings).input_kind == "image"
    assert [(bool(t), n) for t, n in fake.calls] == [(True, 0), (False, 1), (False, 1)]


def test_failures_never_raise():
    """Model server down, or a broken PDF: the document gets status extraction_failed with the reason."""
    settings = get_settings()
    down = extract_document("a.pdf", "pdf", estimate_pdf(), FakeModel(error=ExtractionError("model server down")),
                            settings)
    assert (down.status, down.error) == ("extraction_failed", "model server down")
    broken = extract_document("a.pdf", "pdf", b"%PDF-1.4 broken", FakeModel(), settings)
    assert broken.status == "extraction_failed" and "could not prepare" in broken.error


# --------------------------------------------------------------------------- Postgres


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """An empty test database with the 4 dataset claims loaded (skipped when Postgres is not running)."""
    from conftest import _test_db_ready

    if not _test_db_ready():
        pytest.skip("Postgres not reachable")
    from vericlaim.db import init_db, new_session
    from vericlaim.store import load_dataset

    init_db(reset=True)
    with new_session() as session:
        load_dataset(session, get_settings())
        yield session


def _rows(sql: str):
    from conftest import query as _query

    return _query(sql)


def test_every_field_lands_in_its_column(db):
    """The fields of the model's answer are stored in the right Postgres columns, with the right types."""
    from vericlaim.documents import extract_claim

    extract_claim(db, "CLM-SYN-001", FakeModel(), get_settings())
    row = _rows("""select document_type, document_date, incident_date, reference, location, vehicle_make_model,
                          vehicle_plate, damage_zone, damaged_parts, total_excl_tax, vat, total_incl_tax, currency,
                          jsonb_array_length(line_items), status, model, input_kind
                   from document_extractions where claim_id = 'CLM-SYN-001'""")
    assert len(row) == 1  # the estimate; the SVG photo is not a document
    assert tuple(row[0]) == (
        "expert_report", date(2026, 12, 10), date(2026, 12, 9), "TEST-MA-0001", "Casablanca - Maroc (fictif)",
        "Dacia Dokker", None, "avant gauche", ["pare-chocs avant", "optique avant gauche", "aile avant gauche",
        "capot"], 4940, 988, 5928, "MAD", 6, "ok", "fake-model", "text")


def test_same_file_is_read_once(db):
    """CLM-SYN-001, 003 and 004 share repair-estimate.txt: the model reads it once, the others reuse it."""
    from vericlaim.documents import extract_claim

    fake = FakeModel()
    for claim_id in ("CLM-SYN-001", "CLM-SYN-003", "CLM-SYN-004"):
        extract_claim(db, claim_id, fake, get_settings())
    assert len(fake.calls) == 1
    rows = _rows("select claim_id, total_incl_tax from document_extractions order by claim_id")
    assert [tuple(r) for r in rows] == [("CLM-SYN-001", 5928), ("CLM-SYN-003", 5928), ("CLM-SYN-004", 5928)]
    extract_claim(db, "CLM-SYN-003", fake, get_settings(), force=True)
    assert len(fake.calls) == 2


@pytest.mark.parametrize(("path", "model_type", "expected"), [
    ("data/uploads/X/garage_invoice.pdf", "invoice", True),
    ("data/uploads/X/garage_invoice.pdf", "repair_estimate", False),  # flagged, not overwritten
    ("data/uploads/X/repair_estimate.pdf", "expert_report", True),  # an expert report contains the estimate
    ("data/uploads/X/constat.jpg", None, None),  # the model could not tell
])
def test_declared_type_check(path, model_type, expected):
    from vericlaim.documents import declared_type_for, with_declared_check

    result = extract_document("a.txt", "text", b"Total TTC 10 EUR", FakeModel({"document_type": model_type}),
                              get_settings())
    checked = with_declared_check(result, declared_type_for(path))
    check = [c for c in checked.checks if c.name == "type_matches_declared"][0]
    assert check.ok is expected
    assert checked.fields.document_type == model_type
    if expected is False:
        assert checked.confidence < result.confidence


def test_a_failure_is_stored_with_its_reason(db):
    from vericlaim.documents import extract_claim

    extract_claim(db, "CLM-SYN-001", FakeModel(error=ExtractionError("model server not reachable")), get_settings())
    assert tuple(_rows("select status, error, total_incl_tax from document_extractions")[0]) == (
        "extraction_failed", "model server not reachable", None)


def test_claim_sent_from_the_portal_gets_its_documents_read(db, tmp_path, monkeypatch):
    """POST /claims starts the reading after answering; GET /claims/{id}/documents then returns the fields."""
    from fastapi.testclient import TestClient

    import vericlaim.documents as documents
    from vericlaim.api import app

    settings = get_settings()
    monkeypatch.setattr(type(settings), "uploads_dir", property(lambda self: tmp_path / "uploads"))
    monkeypatch.setattr(settings, "extract_on_submit", True)
    monkeypatch.setattr(documents, "OllamaClient", lambda _settings: FakeModel())
    form = {"policy_id": "POL-SYN-AUTO-001", "contact_email": "claimant@example.com",
            "incident_date": "2026-11-17", "incident_type": "collision",
            "description": "Choc avant gauche.", "estimated_amount_eur": "5928"}
    with TestClient(app) as client:
        sign_in(client, "admin")
        sent = client.post("/claims", data=form, files={
            "damage_closeup": ("IMG.jpg", photo(), "image/jpeg"),
            "repair_estimate": ("rapport.pdf", estimate_pdf(), "application/pdf"),
        }).json()
        docs = client.get(f"/claims/{sent['claim_id']}/documents").json()
    assert [d["path"].rsplit("/", 1)[-1] for d in docs] == ["repair_estimate.pdf"]
    assert docs[0]["declared_type"] == "repair_estimate"
    assert "type_matches_declared" not in docs[0]["failed_checks"]
    # The fake answer (5 928 MAD) is not what this PDF says (1 850 EUR): the rules reader must notice.
    assert "rules_agree_amount" in docs[0]["failed_checks"]
    assert (docs[0]["total_incl_tax"], docs[0]["currency"], docs[0]["status"]) == (5928.0, "MAD", "ok")


# --------------------------------------------------------------------------- EvidenceStore records


@pytest.mark.parametrize(("value", "pages", "kind", "expected"), [
    (5928.0, ["Page one", "TOTAL ESTIMATIF TTC 5 928,00 MAD"], "pdf_pages", "page=2"),
    (date(2026, 12, 10), ["Date d'expertise 10/12/2026", "x"], "pdf_pages", "page=1"),
    (1850.0, ["Zone: aile\nMontant total TTC: 1850 EUR"], "text", "Montant total TTC"),
    (1850.0, [], "image", "page=1"),  # a photo: no text to search
    (1850.0, ["", ""], "pdf_pages", "pages=1-2"),  # a 2-page scan: the page is not known
    (None, ["Total 10"], "pdf_pages", None),
])
def test_locate(value, pages, kind, expected):
    from vericlaim.documents import locate

    assert locate(value, pages, kind, len(pages) or 1) == expected


def test_evidence_records_follow_the_contract(db):
    """The records of a claim match contracts/evidence-store.schema.json and cite the exact place of each fact."""
    import json

    import jsonschema

    from vericlaim.documents import extract_claim

    extract_claim(db, "CLM-SYN-001", FakeModel(), get_settings())
    rows = _rows("select evidence_id, source_type, source_ref, claim, confidence, attributes, agent "
                 "from evidences where claim_id = 'CLM-SYN-001' and agent <> 'form_agent' order by evidence_id")
    records = [dict(evidence_id=r[0], source_type=r[1], source_ref=r[2], claim=r[3], confidence=float(r[4]),
                    attributes=r[5]) for r in rows]
    schema = json.loads((DATASET.parents[1] / "contracts" / "evidence-store.schema.json").read_text())
    store = {"claim_id": "CLM-SYN-001", "domain": "auto", "evidences": records,
             "fraud": {"score": 0, "signals": []}, "consistency": {"status": "consistent", "issues": []}}
    jsonschema.validate(store, schema)
    by_id = {r["evidence_id"]: r for r in records}
    # The fake answer is the expert report: its records are named after that type.
    assert set(by_id) == {"ev-pdf-expert-report-amount", "ev-pdf-expert-report-date",
                          "ev-pdf-expert-report-incident-date", "ev-pdf-expert-report-zone",
                          "ev-pdf-expert-report-vehicle"}
    amount = by_id["ev-pdf-expert-report-amount"]
    assert amount["attributes"]["amount_incl_tax"] == 5928 and amount["attributes"]["currency"] == "MAD"
    assert amount["attributes"]["amount_eur"] is None  # MAD is not EUR: never converted silently
    assert all(r["source_ref"].startswith("data/sample-claim/repair-estimate.txt") for r in records)
    assert {r[6] for r in rows} == {"document_agent"}
    runs = _rows("select agent, status, evidence_count from agent_runs where claim_id = 'CLM-SYN-001' "
                 "and agent <> 'form_agent'")
    assert [tuple(r) for r in runs] == [("document_agent", "ok", 5)]


def test_unreadable_document_gives_one_record(db):
    from vericlaim.documents import extract_claim

    extract_claim(db, "CLM-SYN-001", FakeModel(error=ExtractionError("model server not reachable")), get_settings())
    rows = _rows("select evidence_id, attributes->>'error_state' from evidences where claim_id = 'CLM-SYN-001' "
                 "and agent <> 'form_agent'")
    assert [tuple(r) for r in rows] == [("ev-pdf-repair-estimate-unreadable", "extraction_failed")]


def test_other_steps_records_are_kept(db):
    """Reading the documents again replaces only the 'pdf' records, never an image record of another step."""
    from vericlaim.db import EvidenceRow
    from vericlaim.documents import extract_claim

    db.add(EvidenceRow(claim_id="CLM-SYN-001", evidence_id="ev-image-left-side-damage", source_type="image",
                       source_ref="damage-left-side.svg#left-door", claim="Damage on the left door.",
                       confidence=0.9, attributes={}, agent="image_agent"))
    db.commit()
    extract_claim(db, "CLM-SYN-001", FakeModel(), get_settings())
    extract_claim(db, "CLM-SYN-001", FakeModel(), get_settings(), force=True)
    ids = [r[0] for r in _rows("select evidence_id from evidences where claim_id = 'CLM-SYN-001' "
                               "and agent <> 'form_agent' order by 1")]
    assert "ev-image-left-side-damage" in ids and len(ids) == 6
