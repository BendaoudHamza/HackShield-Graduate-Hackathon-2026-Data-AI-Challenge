import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from vericlaim.models import CaseLabel, Evidence, EvidenceStore

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL_SCHEMA = json.loads((ROOT / "contracts" / "evidence-store.schema.json").read_text(encoding="utf-8"))


def _ev(eid: str, **kw) -> Evidence:
    base = dict(
        evidence_id=eid, source_type="form", source_ref="claim.json#/incident/date",
        claim="Incident date is 2026-11-17.", confidence=1.0, produced_by="test", method="form_field",
    )
    base.update(kw)
    return Evidence(**base)


def test_store_dump_matches_official_schema():
    store = EvidenceStore(claim_id="CLM-X", evidences=[_ev("ev-form-incident-date")])
    jsonschema.validate(store.model_dump(mode="json"), OFFICIAL_SCHEMA)


def test_evidence_id_pattern_enforced():
    with pytest.raises(ValidationError):
        _ev("C-01")


def test_duplicate_ids_rejected():
    store = EvidenceStore(claim_id="CLM-X", evidences=[_ev("ev-a")])
    with pytest.raises(ValueError):
        store.add(_ev("ev-a"))


def test_kit_labels_parse():
    labels = json.loads((ROOT / "data" / "synthetic-dataset" / "expected-results.json").read_text(encoding="utf-8"))
    parsed = [CaseLabel(**x) for x in labels]
    assert [p.claim_id for p in parsed] == [f"CLM-SYN-00{i}" for i in range(1, 5)]
