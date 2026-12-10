import copy
import json

import pytest
from pydantic import ValidationError

from vericlaim.config import DATA_DIR
from vericlaim.models import (
    ConsistencyIssue,
    ConsistencyResult,
    Evidence,
    EvidenceStore,
    FraudResult,
)
from vericlaim.validation import (
    EvidenceStoreValidationError,
    load_evidence_store,
    schema_errors,
    validate_evidence_store,
)

GOLDEN = DATA_DIR / "sample-claim" / "expected-evidence-store.json"


def make_store(**overrides) -> EvidenceStore:
    fields = dict(
        claim_id="CLM-SYN-001",
        evidences=[
            Evidence(evidence_id="ev-form-incident-date", source_type="form",
                     source_ref="claims.json#/0/incident/date",
                     claim="Declared incident date is 2026-11-17.", confidence=1.0,
                     attributes={"incident_date": "2026-11-17"}),
            Evidence(evidence_id="ev-pdf-estimate-amount", source_type="pdf",
                     source_ref="repair-estimate.txt#Montant total TTC",
                     claim="Repair estimate total is 1850 EUR.", confidence=0.99,
                     attributes={"amount_eur": 1850}),
        ],
        fraud={"score": 0.0, "signals": []},
        consistency={"status": "consistent", "issues": []},
    )
    fields.update(overrides)
    return EvidenceStore(**fields)


def test_golden_sample_store_is_compatible():
    raw = json.loads(GOLDEN.read_text(encoding="utf-8"))
    store = load_evidence_store(GOLDEN)
    assert len(store.evidences) == 6
    assert store.to_json_dict() == raw  # lossless round trip


def test_built_store_passes_official_schema():
    store = make_store()
    assert schema_errors(store.to_json_dict()) == []
    assert validate_evidence_store(store) == store


def test_none_fields_are_not_serialised_as_null():
    store = make_store(evidences=[Evidence(evidence_id="ev-a", source_type="form", claim="a", confidence=1)])
    assert "source_ref" not in store.to_json_dict()["evidences"][0]
    validate_evidence_store(store)


@pytest.mark.parametrize(
    "mutate, fragment",
    [
        (lambda s: s["evidences"][0].update(evidence_id="EV_Bad"), "does not match"),
        (lambda s: s["evidences"][0].update(confidence=1.5), "greater than the maximum"),
        (lambda s: s["evidences"][0].update(source_type="video"), "is not one of"),
        (lambda s: s.pop("fraud"), "'fraud' is a required property"),
        (lambda s: s.update(domain="home"), "is not one of"),
        (lambda s: s["consistency"].update(status="ok"), "is not one of"),
        (lambda s: s["evidences"][0].update(source_ref=None), "is not of type 'string'"),
    ],
    ids=["bad-id", "confidence", "source-type", "missing-fraud", "domain", "consistency-status", "null-ref"],
)
def test_invalid_store_rejected_by_schema_with_readable_error(mutate, fragment):
    raw = make_store().to_json_dict()
    mutate(raw)
    with pytest.raises(EvidenceStoreValidationError) as exc:
        validate_evidence_store(raw)
    assert any(fragment in e and e.startswith("schema $") for e in exc.value.errors), exc.value.errors


def test_all_schema_errors_are_reported_at_once():
    raw = make_store().to_json_dict()
    raw["evidences"][0]["confidence"] = -1
    raw["evidences"][1]["evidence_id"] = "bad"
    with pytest.raises(EvidenceStoreValidationError) as exc:
        validate_evidence_store(raw)
    assert len(exc.value.errors) == 2


def test_duplicate_ids_rejected_by_model():
    raw = make_store().to_json_dict()
    raw["evidences"].append(copy.deepcopy(raw["evidences"][0]))
    with pytest.raises(EvidenceStoreValidationError, match="duplicate evidence_id"):
        validate_evidence_store(raw)
    store = make_store()
    with pytest.raises(ValueError, match="duplicate"):
        store.add(store.evidences[0])


def test_unknown_field_rejected_by_model():
    raw = make_store().to_json_dict()
    raw["evidences"][0]["confidance"] = 0.5  # typo: allowed by the schema, caught by the model
    with pytest.raises(EvidenceStoreValidationError, match="model evidences.0.confidance"):
        validate_evidence_store(raw)


def test_direct_construction_rejects_invalid_values():
    with pytest.raises(ValidationError):
        Evidence(evidence_id="ev-x", source_type="form", claim="x", confidence=2)


def test_contradictory_evidence_coexists():
    store = make_store()
    store.add(Evidence(evidence_id="ev-pdf-estimate-date", source_type="pdf",
                       source_ref="repair-estimate.txt#Date du devis",
                       claim="Repair estimate is dated 2026-11-16.", confidence=0.99,
                       attributes={"estimate_date": "2026-11-16"}))
    consistency = ConsistencyResult(status="inconsistent", issues=[ConsistencyIssue(
        description="Estimate date precedes the declared incident date.",
        evidence_ids=["ev-pdf-estimate-date", "ev-form-incident-date"], severity="material")])
    store.consistency = consistency.to_store()
    store.fraud = FraudResult(score=0.0, risk="low").to_store()

    validated = validate_evidence_store(store)
    assert {"ev-form-incident-date", "ev-pdf-estimate-date"} <= validated.ids()
    assert validated.get("ev-form-incident-date").attributes["incident_date"] == "2026-11-17"
    assert validated.get("ev-pdf-estimate-date").attributes["estimate_date"] == "2026-11-16"
    assert validated.consistency.status == "inconsistent"
    assert "ev-pdf-estimate-date" in validated.consistency.issues[0]


def test_store_supports_every_modality_and_missing_evidence():
    store = make_store()
    for i, src in enumerate(["image", "audio", "contract"]):
        store.add(Evidence(evidence_id=f"ev-{src}-{i}", source_type=src, claim=src, confidence=0.5))
    store.add(Evidence(evidence_id="ev-form-missing-repair-estimate", source_type="form",
                       claim="No repair estimate was provided.", confidence=1.0,
                       attributes={"status": "missing", "missing": "repair_estimate"}))
    validated = validate_evidence_store(store)
    assert {e.source_type.value for e in validated.evidences} == {"form", "pdf", "image", "audio", "contract"}
    assert validated.get("ev-form-missing-repair-estimate").status == "missing"
