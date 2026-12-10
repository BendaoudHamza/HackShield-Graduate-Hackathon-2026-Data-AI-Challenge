import json
import re
from collections import Counter

import pytest

from vericlaim.agents import IntakeNotProcessableError, form_policy
from vericlaim.config import DATA_DIR
from vericlaim.intake import intake_claim, intake_file, load_policies
from vericlaim.models import EvidenceStore, IntakeStatus, SourceType
from vericlaim.validation import validate_evidence_store

SYNTHETIC_CLAIMS = DATA_DIR / "synthetic-dataset" / "claims.json"
SAMPLE_CLAIM = DATA_DIR / "sample-claim" / "claim.json"
GOLDEN = DATA_DIR / "sample-claim" / "expected-evidence-store.json"


@pytest.fixture(scope="module")
def policies():
    return load_policies()


@pytest.fixture(scope="module")
def synthetic(policies):
    return {r.claim_id: r for r in intake_file(SYNTHETIC_CLAIMS, policies=policies)}


@pytest.fixture(scope="module")
def sample(policies):
    return intake_file(SAMPLE_CLAIM, policies=policies)[0]


def by_id(evidences):
    return {e.evidence_id: e for e in evidences}


def store(claim_id, evidences):
    return EvidenceStore(claim_id=claim_id, evidences=evidences, fraud={"score": 0, "signals": []},
                         consistency={"status": "consistent", "issues": []})


def test_claim_fields_become_one_evidence_each(synthetic):
    evs = by_id(form_policy.run(synthetic["CLM-SYN-001"]))
    assert evs["ev-form-incident-date"].attributes == {"incident_date": "2026-11-17"}
    assert evs["ev-form-incident-type"].attributes == {"incident_type": "collision"}
    assert evs["ev-form-description"].attributes == {"description": "Lateral impact while parking."}
    assert evs["ev-form-declared-amount"].attributes == {"amount_eur": 1850}
    assert evs["ev-form-reported-by"].attributes == {"reported_by": "policyholder"}
    for ev in evs.values():  # one fact per evidence
        assert ev.attributes is None or len([k for k in ev.attributes if k not in ("policy_id", "status")]) <= 1


def test_source_refs_point_to_original_json_fields(synthetic, sample):
    syn = by_id(form_policy.run(synthetic["CLM-SYN-003"]))
    assert syn["ev-form-declared-amount"].source_ref == "data/synthetic-dataset/claims.json#/2/estimated_amount_eur"
    smp = by_id(form_policy.run(sample))
    # sample layout keeps the amount inside "incident"
    assert smp["ev-form-declared-amount"].source_ref == "data/sample-claim/claim.json#/incident/estimated_amount_eur"
    assert smp["ev-form-incident-date"].source_ref == "data/sample-claim/claim.json#/incident/date"
    raw = json.loads(SAMPLE_CLAIM.read_text(encoding="utf-8"))
    assert raw["incident"]["estimated_amount_eur"] == smp["ev-form-declared-amount"].attributes["amount_eur"]


def test_registry_policy_facts(synthetic):
    evs = by_id(form_policy.run(synthetic["CLM-SYN-003"]))
    assert evs["ev-policy-reference"].attributes["policy_id"] == "POL-SYN-AUTO-003"
    assert evs["ev-policy-effective-from"].attributes["effective_from"] == "2026-06-01"
    assert evs["ev-policy-effective-to"].attributes["effective_to"] == "2026-12-31"
    assert evs["ev-policy-coverage"].attributes["coverage"] == ["collision_damage"]
    assert evs["ev-policy-deductible"].attributes["deductible_eur"] == 750
    assert evs["ev-policy-product"].attributes["product"] == "auto-standard"
    assert {e.source_type for k, e in evs.items() if k.startswith("ev-policy-")} == {SourceType.CONTRACT}


def test_embedded_policy_used_and_dates_not_invented(sample):
    evs = by_id(form_policy.run(sample))
    assert sample.policy is None
    assert evs["ev-policy-reference"].attributes == {"policy_id": "POL-SYN-001"}
    assert evs["ev-policy-coverage"].attributes["coverage"] == ["dommages collision"]
    assert evs["ev-policy-deductible"].attributes["deductible_eur"] == 300
    assert evs["ev-policy-deductible"].source_type == SourceType.FORM  # stated by the claimant, not the registry
    assert "ev-policy-effective-from" not in evs and "ev-policy-effective-to" not in evs
    gap = evs["ev-policy-missing-effective-period"]
    assert gap.status == "missing" and gap.attributes["missing"] == "policy_effective_period"


def test_optional_sample_fields_and_missing_type(sample):
    evs = by_id(form_policy.run(sample))
    assert evs["ev-form-incident-location"].attributes == {"location": "Parking public - zone A"}
    assert evs["ev-form-declared-at"].attributes == {"declared_at": "2026-11-18T09:30:00+00:00"}
    assert "ev-form-incident-type" not in evs
    assert evs["ev-form-missing-incident-type"].status == "missing"
    assert "ev-form-reported-by" not in evs  # absent optional field: no evidence, nothing invented


def test_missing_repair_estimate_is_explicit(synthetic):
    evs = by_id(form_policy.run(synthetic["CLM-SYN-002"]))
    gap = evs["ev-form-missing-repair-estimate"]
    assert gap.status == "missing"
    assert gap.attributes == {"status": "missing", "missing": "repair_estimate"}
    assert gap.confidence == 1.0
    assert gap.source_ref == "data/synthetic-dataset/claims.json#/1/attachments"
    assert not any(k.startswith("ev-form-missing") for k in by_id(form_policy.run(synthetic["CLM-SYN-001"])))


def claim(tmp_path, policies, **changes):
    raw = {"claim_id": "CLM-T", "policy_id": "POL-SYN-AUTO-001",
           "incident": {"date": "2026-11-17", "type": "collision", "description": "x"},
           "estimated_amount_eur": 100, "attachments": []}
    raw.update(changes)
    return intake_claim(raw, policies=policies, base_dir=tmp_path, allowed_root=tmp_path)


def test_every_missing_item_gets_a_record(tmp_path, policies):
    intake = claim(tmp_path, policies, incident={"date": "2026-11-17", "type": "collision", "description": "  "})
    assert intake.status == IntakeStatus.VALID_WITH_GAPS
    evs = by_id(form_policy.run(intake))
    assert {k for k in evs if k.startswith("ev-form-missing-")} == {
        "ev-form-missing-description", "ev-form-missing-damage-photo", "ev-form-missing-repair-estimate"}
    assert "ev-form-description" not in evs


def test_contradicting_embedded_deductible_kept_separately(tmp_path, policies):
    intake = claim(tmp_path, policies, policy={"policy_id": "POL-SYN-AUTO-001", "deductible_eur": 999})
    evs = by_id(form_policy.run(intake))
    assert evs["ev-policy-deductible"].attributes["deductible_eur"] == 300
    assert evs["ev-form-policy-deductible"].attributes["deductible_eur"] == 999


def test_invalid_intake_is_refused(tmp_path, policies):
    intake = claim(tmp_path, policies, policy_id="POL-UNKNOWN")
    assert intake.status == IntakeStatus.INVALID_INPUT
    with pytest.raises(IntakeNotProcessableError):
        form_policy.run(intake)


def test_ids_follow_convention_and_are_unique(synthetic, sample):
    for intake in [*synthetic.values(), sample]:
        evs = form_policy.run(intake)
        ids = [e.evidence_id for e in evs]
        assert not [i for i, n in Counter(ids).items() if n > 1]
        assert all(re.fullmatch(r"ev-(form|policy)-[a-z0-9-]+", i) for i in ids)
        assert all(e.confidence == 1.0 for e in evs)  # form/registry facts and certain absences
        validate_evidence_store(store(intake.claim_id, evs))


def test_deterministic(synthetic):
    assert form_policy.run(synthetic["CLM-SYN-001"]) == form_policy.run(synthetic["CLM-SYN-001"])


def test_matches_golden_form_fact(sample):
    golden = {e["evidence_id"]: e for e in json.loads(GOLDEN.read_text(encoding="utf-8"))["evidences"]}
    ev = by_id(form_policy.run(sample))["ev-form-incident-date"]
    assert ev.attributes == golden["ev-form-incident-date"]["attributes"]
    assert ev.confidence == golden["ev-form-incident-date"]["confidence"]
