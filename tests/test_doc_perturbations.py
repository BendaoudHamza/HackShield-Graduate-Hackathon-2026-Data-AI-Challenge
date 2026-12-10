"""Document-perturbation split (eval/doc_perturbations.py): labels are valid and each quote has the intended form."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("reportlab")
pytest.importorskip("pypdfium2")

from eval.doc_perturbations import KINDS, build, write  # noqa: E402
from vericlaim.ingest.filetype import detect  # noqa: E402
from vericlaim.models.decision import CaseLabel  # noqa: E402

EXPECTED_TYPE = {"pdf_text": ("pdf_text", True), "scan_200dpi": ("pdf_scanned", True),
                 "scan_45dpi": ("pdf_scanned", True), "truncated_pdf": ("pdf_text", False)}


def test_split_labels_and_quote_forms(tmp_path):
    drafts = build(seed=3, draws=1)
    write(tmp_path, drafts, seed=3, draws=1)
    labels = json.loads((tmp_path / "labels.json").read_text(encoding="utf-8"))
    claims = json.loads((tmp_path / "claims.json").read_text(encoding="utf-8"))
    assert [lab["perturbation"] for lab in labels] == list(KINDS)
    for lab, claim in zip(labels, claims, strict=True):
        CaseLabel(**lab)
        assert set(lab["expected_fields"]) == {"incident_date", "quote_amount_eur", "quote_date"}
        quote = next(p for p in claim["attachments"] if "/documents/" in p)
        detected, readable, _ = detect((tmp_path / quote).read_bytes())
        assert (detected, readable) == EXPECTED_TYPE[lab["perturbation"]]
    by_kind = {lab["perturbation"]: lab for lab in labels}
    assert by_kind["scan_200dpi"]["route"] == "automatic"
    assert by_kind["scan_45dpi"]["route"] == by_kind["truncated_pdf"]["route"] == "human_review"
    assert by_kind["truncated_pdf"]["expected_error_states"] == ["low_quality"]
