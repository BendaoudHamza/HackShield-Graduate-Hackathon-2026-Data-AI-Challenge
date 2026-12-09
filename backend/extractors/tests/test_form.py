import asyncio
import json
from pathlib import Path

import jsonschema
import pytest

from claimshield.agents import AgentRequest, extract_for_request
from claimshield.models import EvidenceStore
from extractors.form import FormAgent, extract_from_mapping

ROOT = Path(__file__).resolve().parents[3]
SAMPLE_CLAIM = ROOT / "data" / "sample-claim" / "claim.json"
SYNTHETIC_CLAIMS = ROOT / "data" / "synthetic-dataset" / "claims.json"
OFFICIAL_SCHEMA = json.loads((ROOT / "contracts" / "evidence-store.schema.json").read_text())


def request(asset_id="form-01", source_type="form", claim_id="CLM-DEMO-001", source_ref="claim.json"):
    return AgentRequest(claim_id=claim_id, asset_id=asset_id, source_type=source_type, source_ref=source_ref)


def agent_for(content: bytes) -> FormAgent:
    return FormAgent(lambda r: content)


def run(agent, req):
    return asyncio.run(extract_for_request(agent, req))


def by_field(result):
    return {e.attributes.field: e for e in result.evidences}


def test_sample_claim_extracts_declared_fields():
    result = run(agent_for(SAMPLE_CLAIM.read_bytes()), request())

    assert result.agent == "form" and result.status == "success" and result.errors == []
    fields = by_field(result)
    assert fields["incident_date"].attributes.value == "2026-11-17"
    assert fields["incident_date"].evidence_id == "ev-form-form-01-incident-date"
    assert fields["incident_date"].source_ref == "claim.json#/incident/date"
    assert fields["policy_id"].attributes.value == "POL-SYN-001"
    assert fields["estimated_amount_eur"].attributes.value == 1850
    assert result.metrics.model is None


def test_datetime_is_normalized_and_original_kept():
    reported = by_field(run(agent_for(SAMPLE_CLAIM.read_bytes()), request()))["reported_date"]

    assert reported.attributes.value == "2026-11-18"
    assert reported.attributes.model_extra["source_text"] == "2026-11-18T09:30:00Z"


def test_output_fits_shared_store_and_official_schema():
    result = run(agent_for(SAMPLE_CLAIM.read_bytes()), request())
    store = EvidenceStore(
        claim_id="CLM-DEMO-001",
        domain="auto",
        evidences=[e.model_dump(mode="json") for e in result.evidences],
        fraud={"score": 0, "signals": []},
        consistency={"status": "consistent", "issues": []},
    )
    jsonschema.validate(store.model_dump(mode="json", exclude_none=True), OFFICIAL_SCHEMA)


@pytest.mark.parametrize("index", range(4))
def test_synthetic_layout_is_supported(index):
    claim = json.loads(SYNTHETIC_CLAIMS.read_text())[index]
    result = extract_from_mapping(request(claim_id=claim["claim_id"]), claim)

    assert result.status == "success"
    fields = by_field(result)
    assert fields["policy_id"].attributes.value == claim["policy_id"]
    assert fields["incident_type"].attributes.value == claim["incident"]["type"]
    assert fields["estimated_amount_eur"].attributes.value == claim["estimated_amount_eur"]


def test_ids_are_stable_and_distinct_across_assets():
    claim = json.loads(SAMPLE_CLAIM.read_text())
    ids = lambda asset: [e.evidence_id for e in extract_from_mapping(request(asset), claim).evidences]

    assert ids("form-a") == ids("form-a")
    assert not set(ids("form-a")) & set(ids("form-b"))


def test_missing_fields_are_not_invented():
    result = extract_from_mapping(request(), {"incident": {"date": "2026-11-17"}})

    assert result.status == "success"
    assert set(by_field(result)) == {"incident_date"}


def test_mixed_valid_and_invalid_fields_is_partial():
    claim = {"policy_id": "POL-X", "incident": {"date": "2026-13-45"}, "estimated_amount_eur": "1850"}
    result = extract_from_mapping(request(), claim)

    assert result.status == "partial"
    assert result.errors == ["invalid_input"]
    assert set(by_field(result)) == {"policy_id"}


def test_european_date_is_normalized():
    result = extract_from_mapping(request(), {"incident": {"date": "17/11/2026"}})
    assert by_field(result)["incident_date"].attributes.value == "2026-11-17"


@pytest.mark.parametrize("bad", [-5, True, "1850"])
def test_only_invalid_values_fails(bad):
    result = extract_from_mapping(request(), {"estimated_amount_eur": bad})

    assert result.status == "failed" and result.evidences == []
    assert result.errors == ["invalid_input"]


def test_overlong_text_is_rejected_not_truncated():
    result = extract_from_mapping(request(), {"incident": {"description": "x" * 2000}})
    assert result.status == "failed" and result.errors == ["invalid_input"]


def test_non_object_and_empty_forms():
    assert extract_from_mapping(request(), ["a"]).errors == ["invalid_input"]
    empty = extract_from_mapping(request(), {})
    assert empty.status == "failed" and empty.errors == ["extraction_failed"]


def test_missing_asset_reports_missing_document():
    def loader(r):
        raise LookupError("missing_document")

    result = run(FormAgent(loader), request())
    assert result.status == "failed" and result.errors == ["missing_document"]


def test_corrupt_file_reports_invalid_input():
    result = run(agent_for(b"{ not json \xff"), request())
    assert result.status == "failed" and result.errors == ["invalid_input"]


def test_wrong_modality_is_refused():
    result = asyncio.run(FormAgent(lambda r: b"{}").extract(request(source_type="image")))
    assert result.status == "failed" and result.errors == ["invalid_input"]
