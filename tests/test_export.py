"""Tests for downloadable decision and batch artifacts."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from vericlaim.config import Settings
from vericlaim.export import (
    audit_json,
    batch_bundle_zip,
    batch_csv,
    bundle_zip,
    claim_slug,
    decision_json,
    evidence_csv,
    letter_text,
)
from vericlaim.ingest.policy import PolicyBook
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry


@pytest.fixture()
def pipeline(tmp_path, synthetic_dir):
    registry = load_clause_registry(
        synthetic_dir / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(synthetic_dir / "policies.json")
    return Pipeline(registry, book, Settings(var_dir=tmp_path / "var"))


@pytest.fixture()
def sample_result(pipeline, sample_claim_dir):
    return pipeline.run_sync(sample_claim_dir)


def second_claim(sample_claim_dir: Path, tmp_path: Path) -> Path:
    target = tmp_path / "second-claim"
    shutil.copytree(sample_claim_dir, target)
    payload = json.loads((target / "claim.json").read_text(encoding="utf-8"))
    payload["claim_id"] = "CLM-DEMO-002"
    (target / "claim.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    return target


def test_decision_json(sample_result):
    payload = json.loads(decision_json(sample_result))
    assert payload["claim_id"] == "CLM-DEMO-001"
    assert payload["decision"] == "covered"
    assert payload["eligible_amount_eur"] == 1550.0
    assert "ev-form-incident-date" in payload["citations"]


def test_audit_json_contains_evidence_and_timings(sample_result):
    payload = json.loads(audit_json(sample_result))
    assert payload["decision"]["claim_id"] == "CLM-DEMO-001"
    assert payload["evidence"]
    assert payload["timings_ms"]


def test_evidence_csv_has_header_and_rows(sample_result):
    text = evidence_csv(sample_result)
    assert text.startswith("evidence_id,source,confidence,conclusion")
    assert "ev-form-incident-date" in text
    assert "ev-image-side-front-left-door" in text


def test_letter_text_is_never_empty(sample_result):
    assert "CLM-DEMO-001" in letter_text(sample_result)


def test_bundle_zip_contains_all_artifacts(sample_result):
    with zipfile.ZipFile(io.BytesIO(bundle_zip(sample_result))) as archive:
        assert set(archive.namelist()) == {
            "decision.json",
            "audit.json",
            "evidence.csv",
            "letter.txt",
        }
        assert json.loads(archive.read("decision.json"))["claim_id"] == "CLM-DEMO-001"


def test_batch_csv_and_bundle(pipeline, sample_claim_dir, tmp_path, sample_result):
    other = pipeline.run_sync(second_claim(sample_claim_dir, tmp_path))
    results = [sample_result, other]

    rows = batch_csv(results).splitlines()
    assert rows[0].startswith("claim_id,decision,route,fraud_score")
    assert len(rows) == 3
    assert "CLM-DEMO-001" in rows[1]
    assert "CLM-DEMO-002" in rows[2]

    with zipfile.ZipFile(io.BytesIO(batch_bundle_zip(results))) as archive:
        names = set(archive.namelist())
        assert "results.csv" in names
        assert "CLM-DEMO-001/decision.json" in names
        assert "CLM-DEMO-002/decision.json" in names


def test_claim_slug_is_safe(sample_result):
    assert claim_slug(sample_result) == "CLM-DEMO-001"
