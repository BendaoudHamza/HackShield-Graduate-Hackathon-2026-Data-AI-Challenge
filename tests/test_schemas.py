"""Premiers tests : les schemas acceptent les donnees du kit et rejettent l'invalide."""
import json

import jsonschema
import pytest
from pydantic import ValidationError

from vericlaim.config import SAMPLE_CLAIM_DIR, SYNTHETIC_DIR
from vericlaim.schemas import Claim, Evidence, EvidenceStore, Policy
from vericlaim.validators.schema import validate_evidence_store_json


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_claims_and_policies_are_valid():
    claims = [Claim(**c) for c in load(SYNTHETIC_DIR / "claims.json")]
    policies = [Policy(**p) for p in load(SYNTHETIC_DIR / "policies.json")]
    assert len(claims) == 4 and len(policies) == 4


def test_sample_evidence_store_matches_contract():
    data = load(SAMPLE_CLAIM_DIR / "expected-evidence-store.json")
    validate_evidence_store_json(data)
    store = EvidenceStore(**data)
    assert "ev-form-incident-date" in store.ids()


def test_invalid_evidence_id_is_rejected():
    with pytest.raises(ValidationError):
        Evidence(evidence_id="BAD ID", source_type="form", claim="x", confidence=1)


def test_invalid_store_rejected_by_json_contract():
    with pytest.raises(jsonschema.ValidationError):
        validate_evidence_store_json({"claim_id": "X"})
