import asyncio
import json
from pathlib import Path

import jsonschema
import pytest

from claimshield.models import EvidenceStore, ExtractionRequest
from extractors.form import FormExtractor, extract_from_mapping

ROOT = Path(__file__).resolve().parents[3]
SAMPLE_CLAIM = ROOT / "data" / "sample-claim" / "claim.json"
SYNTHETIC_CLAIMS = ROOT / "data" / "synthetic-dataset" / "claims.json"
OFFICIAL_SCHEMA = json.loads((ROOT / "contracts" / "evidence-store.schema.json").read_text())


def request(asset_id="claim-form", source_type="form", claim_id="CLM-DEMO-001"):
    return ExtractionRequest(claim_id=claim_id, asset_id=asset_id, source_type=source_type)


def run(extractor, req):
    return asyncio.run(extractor.extract(req))


def by_field(result):
    return {e.attributes["field"]: e for e in result.evidences}


def test_sample_claim_extracts_declared_fields():
    req = request()
    result = run(FormExtractor(lambda r: SAMPLE_CLAIM), req)

    assert result.status == "ok"
    fields = by_field(result)
    assert fields["incident_date"].attributes["value"] == "2026-11-17"
    assert fields["incident_date"].evidence_id == "ev-form-claim-form-incident-date"
    assert fields["incident_date"].source_ref == "claim.json#/incident/date"
    assert fields["policy_id"].attributes["value"] == "POL-SYN-001"
    assert fields["estimated_amount_eur"].attributes["value"] == 1850
    assert fields["reported_date"].attributes["value"] == "2026-11-18T09:30:00Z"
    assert result.for_request(req) == result.evidences


def test_output_fits_shared_store_and_official_schema():
    result = run(FormExtractor(lambda r: SAMPLE_CLAIM), request())
    store = EvidenceStore(
        claim_id="CLM-DEMO-001",
        domain="auto",
        evidences=result.evidences,
        fraud={"score": 0, "signals": []},
        consistency={"status": "consistent", "issues": []},
    )
    jsonschema.validate(store.model_dump(exclude_none=True), OFFICIAL_SCHEMA)
    for ev in result.evidences:
        assert {"field", "value", "extraction_method"} <= ev.attributes.keys()


@pytest.mark.parametrize("index", range(4))
def test_synthetic_layout_is_supported(index):
    claim = json.loads(SYNTHETIC_CLAIMS.read_text())[index]
    result = extract_from_mapping(request(claim_id=claim["claim_id"]), claim, "claims.json")

    assert result.status == "ok"
    fields = by_field(result)
    assert fields["policy_id"].attributes["value"] == claim["policy_id"]
    assert fields["incident_type"].attributes["value"] == claim["incident"]["type"]
    assert fields["estimated_amount_eur"].attributes["value"] == claim["estimated_amount_eur"]


def test_ids_are_stable_and_distinct_across_assets():
    claim = json.loads(SAMPLE_CLAIM.read_text())
    first = extract_from_mapping(request("form-a"), claim, "claim.json")
    retry = extract_from_mapping(request("form-a"), claim, "claim.json")
    other = extract_from_mapping(request("form-b"), claim, "claim.json")

    ids_a = [e.evidence_id for e in first.evidences]
    assert ids_a == [e.evidence_id for e in retry.evidences]
    assert not set(ids_a) & {e.evidence_id for e in other.evidences}


def test_missing_fields_are_not_invented():
    result = extract_from_mapping(request(), {"incident": {"date": "2026-11-17"}}, "claim.json")

    assert result.status == "ok"
    assert set(by_field(result)) == {"incident_date"}


def test_invalid_values_are_dropped():
    claim = {"policy_id": "POL-X", "incident": {"date": "17/11/2026"}, "estimated_amount_eur": "1850"}
    result = extract_from_mapping(request(), claim, "claim.json")

    assert result.status == "ok"
    assert set(by_field(result)) == {"policy_id"}


@pytest.mark.parametrize("bad", [-5, True, "1850"])
def test_only_invalid_values_gives_invalid_input(bad):
    result = extract_from_mapping(request(), {"estimated_amount_eur": bad}, "claim.json")

    assert result.status == "invalid_input"
    assert result.evidences == []
    assert "estimated_amount_eur" in result.diagnostic


def test_overlong_text_is_rejected_not_truncated():
    result = extract_from_mapping(request(), {"incident": {"description": "x" * 2000}}, "claim.json")

    assert result.status == "invalid_input"


def test_non_object_and_empty_forms():
    assert extract_from_mapping(request(), ["a"], "claim.json").status == "invalid_input"
    assert extract_from_mapping(request(), {}, "claim.json").status == "extraction_failed"


def test_missing_and_corrupt_files(tmp_path):
    missing = run(FormExtractor(lambda r: tmp_path / "nope.json"), request())
    assert missing.status == "invalid_input" and "missing" in missing.diagnostic

    bad = tmp_path / "claim.json"
    bad.write_bytes(b"{ not json \xff")
    corrupt = run(FormExtractor(lambda r: bad), request())
    assert corrupt.status == "invalid_input" and "not readable" in corrupt.diagnostic


def test_unknown_asset_in_resolver():
    assets = {}
    result = run(FormExtractor(lambda r: assets[r.asset_id]), request())
    assert result.status == "invalid_input"


def test_wrong_modality_is_refused():
    result = run(FormExtractor(lambda r: SAMPLE_CLAIM), request(source_type="image"))
    assert result.status == "invalid_input"
