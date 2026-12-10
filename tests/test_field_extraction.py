"""Field extraction scorer (eval/field_extraction.py): a wrong or missing field must show up as a miss."""

from __future__ import annotations

import json

from eval.field_extraction import compute


def _store(tmp_path, cid: str, evidences: list[dict]) -> None:
    (tmp_path / cid).mkdir()
    (tmp_path / cid / "evidence_store.json").write_text(json.dumps({"claim_id": cid, "evidences": evidences}),
                                                        encoding="utf-8")


def _ev(eid: str, **attrs) -> dict:
    return {"evidence_id": eid, "attributes": attrs}


ATTACHMENTS = _ev("ev-form-attachments", attachments=[
    {"attachment_id": "att-1", "detected_type": "pdf_scanned", "readable": True}])


def test_exact_wrong_and_missing_fields_are_scored_per_kind(tmp_path):
    _store(tmp_path, "C-1", [ATTACHMENTS, _ev("ev-form-incident-date", incident_date="2026-05-01"),
                             _ev("ev-quote-amount", attachment_id="att-1", amount_eur=1849.99)])
    labels = [{"claim_id": "C-1", "expected_fields": {"incident_date": "2026-05-01", "quote_amount_eur": 1850.0,
                                                      "quote_date": "2026-05-02"}}]
    m = compute(labels, tmp_path)
    assert m["overall"] == {"n": 3, "exact": 1, "exact_match": round(1 / 3, 4)}
    assert m["by_kind"]["pdf_scanned"] == {"n": 2, "exact": 0, "exact_match": 0.0}
    assert {r["field"] for r in m["misses"]} == {"quote_amount_eur", "quote_date"}


def test_missing_output_counts_as_miss_and_unreadable_kind_is_named(tmp_path):
    _store(tmp_path, "C-2", [_ev("ev-form-attachments", attachments=[
        {"attachment_id": "att-1", "detected_type": "pdf_text", "readable": False}]),
        _ev("ev-quote-unreadable", attachment_id="att-1", readable=False)])
    labels = [{"claim_id": "C-2", "expected_fields": {"quote_amount_eur": 900.0}},
              {"claim_id": "C-3", "expected_fields": {"incident_date": "2026-01-01"}},
              {"claim_id": "C-4", "expected_fields": {}}]
    m = compute(labels, tmp_path)
    assert m["overall"]["exact"] == 0 and m["n_cases_with_fields"] == 2
    assert "pdf_text (unreadable)" in m["by_kind"]
