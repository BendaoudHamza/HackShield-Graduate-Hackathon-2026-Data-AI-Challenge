"""EvidenceStore construction and JSON Schema validation."""

import copy
import json
from collections.abc import Callable

import pytest

from vericlaim.agents import DocumentAgent, FormAgent, ImageAgent, PolicyAgent
from vericlaim.config import SAMPLE_EXPECTED_STORE
from vericlaim.contract import load_contract
from vericlaim.evidence import (
    EvidenceStoreError,
    build_evidence_store,
    store_to_dict,
    validate_store_dict,
)
from vericlaim.models import ClaimInput, Evidence, EvidenceStore


def _expected() -> dict:
    return json.loads(SAMPLE_EXPECTED_STORE.read_text(encoding="utf-8"))


def test_expected_sample_store_validates() -> None:
    data = _expected()
    validate_store_dict(data)
    store = EvidenceStore.model_validate(data)
    assert len(store.evidences) == 6


def test_store_from_clm_syn_001_validates(syn_claim: Callable[[str], ClaimInput]) -> None:
    claim = syn_claim("CLM-SYN-001")
    results = [agent.run(claim) for agent in (FormAgent(), DocumentAgent(), ImageAgent(), PolicyAgent())]
    store = build_evidence_store(claim.claim_id, [*results, load_contract().to_evidences()])
    data = store_to_dict(store)
    validate_store_dict(data)
    ids = store.ids()
    assert {"ev-form-incident-date", "ev-pdf-estimate-amount", "ev-image-damage-left-side"} <= ids
    assert {"ev-policy-deductible", "ev-contract-c-01", "ev-contract-c-05"} <= ids
    assert store.fraud.score == 0.0 and store.consistency.status == "consistent"
    assert store.get("ev-pdf-estimate-amount") is not None
    assert store.get("ev-does-not-exist") is None


def test_duplicate_ids_rejected() -> None:
    ev = Evidence(evidence_id="ev-form-x", source_type="form", claim="x", confidence=1.0)
    with pytest.raises(EvidenceStoreError, match="duplicate evidence_id"):
        build_evidence_store("CLM-T", [[ev], [ev.model_copy()]])


def test_duplicate_ids_rejected_in_raw_dict() -> None:
    data = _expected()
    data["evidences"].append(copy.deepcopy(data["evidences"][0]))
    with pytest.raises(EvidenceStoreError, match="duplicate evidence_id"):
        validate_store_dict(data)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("evidences", 0, "evidence_id"), "EV-Bad_ID"),
        (("evidences", 0, "source_type"), "video"),
        (("evidences", 0, "confidence"), 1.5),
        (("fraud", "score"), -0.1),
        (("consistency", "status"), "maybe"),
        (("domain",), "home"),
    ],
)
def test_schema_violations_rejected(path: tuple, value: object) -> None:
    data = _expected()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(EvidenceStoreError, match="invalid EvidenceStore"):
        validate_store_dict(data)


def test_missing_required_field_rejected() -> None:
    data = _expected()
    del data["consistency"]
    with pytest.raises(EvidenceStoreError, match="consistency"):
        validate_store_dict(data)


def test_none_source_ref_is_omitted() -> None:
    ev = Evidence(evidence_id="ev-form-x", source_type="form", claim="x", confidence=1.0)
    store = build_evidence_store("CLM-T", [[ev]])
    assert "source_ref" not in store_to_dict(store)["evidences"][0]
