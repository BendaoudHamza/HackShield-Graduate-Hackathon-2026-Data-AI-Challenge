"""A1 contract test: the official sample EvidenceStore is valid for BOTH validators, and broken
documents are rejected. The two validators differ, so each case says which one must reject it:

- official JSON Schema (contracts/evidence-store.schema.json): shape, enums, ranges, id pattern;
- our Pydantic models (backend/models.py): the same, plus unknown fields and duplicate ids
  (our rules, docs/CONTRACT.md), which the official schema accepts.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from models import EvidenceStore

Mutation = Callable[[dict[str, Any]], None]


def _drop_claim_id(d: dict[str, Any]) -> None:
    del d["claim_id"]


def _bad_domain(d: dict[str, Any]) -> None:
    d["domain"] = "home"


def _bad_evidence_id(d: dict[str, Any]) -> None:
    d["evidences"][0]["evidence_id"] = "EV-1"


def _bad_source_type(d: dict[str, Any]) -> None:
    d["evidences"][0]["source_type"] = "video"


def _confidence_above_one(d: dict[str, Any]) -> None:
    d["evidences"][0]["confidence"] = 1.5


def _fraud_score_above_one(d: dict[str, Any]) -> None:
    d["fraud"]["score"] = 1.2


def _bad_consistency_status(d: dict[str, Any]) -> None:
    d["consistency"]["status"] = "maybe"


def _duplicate_evidence_id(d: dict[str, Any]) -> None:
    d["evidences"][1]["evidence_id"] = d["evidences"][0]["evidence_id"]


def _unknown_top_level_field(d: dict[str, Any]) -> None:
    d["decision"] = "covered"


# (case id, mutation, does the OFFICIAL schema also reject it?)
BROKEN_DOCUMENTS: list[tuple[str, Mutation, bool]] = [
    ("missing-claim-id", _drop_claim_id, True),
    ("domain-not-auto", _bad_domain, True),
    ("bad-evidence-id-pattern", _bad_evidence_id, True),
    ("bad-source-type", _bad_source_type, True),
    ("confidence-above-one", _confidence_above_one, True),
    ("fraud-score-above-one", _fraud_score_above_one, True),
    ("bad-consistency-status", _bad_consistency_status, True),
    ("duplicate-evidence-id", _duplicate_evidence_id, False),
    ("unknown-top-level-field", _unknown_top_level_field, False),
]


def test_sample_store_passes_the_official_schema(
    official_schema: dict[str, Any], sample_store: dict[str, Any]
) -> None:
    Draft202012Validator.check_schema(official_schema)
    assert list(Draft202012Validator(official_schema).iter_errors(sample_store)) == []


def test_sample_store_passes_our_models_and_round_trips(sample_store: dict[str, Any]) -> None:
    store = EvidenceStore.model_validate(sample_store)
    assert store.claim_id == "CLM-DEMO-001"
    assert len(store.evidences) == 6
    assert store.to_schema_dict() == sample_store  # nothing added, nothing lost


def test_there_are_nine_broken_documents() -> None:
    assert len(BROKEN_DOCUMENTS) == 9


@pytest.mark.parametrize(
    ("mutate", "schema_rejects"),
    [(m, s) for _, m, s in BROKEN_DOCUMENTS],
    ids=[i for i, _, _ in BROKEN_DOCUMENTS],
)
def test_broken_documents_are_rejected(
    official_schema: dict[str, Any],
    sample_store: dict[str, Any],
    mutate: Mutation,
    schema_rejects: bool,
) -> None:
    broken = copy.deepcopy(sample_store)
    mutate(broken)

    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(broken)

    schema_errors = list(Draft202012Validator(official_schema).iter_errors(broken))
    assert bool(schema_errors) is schema_rejects


def test_a_boolean_is_not_a_confidence(sample_store: dict[str, Any]) -> None:
    sample_store["evidences"][0]["confidence"] = True
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(sample_store)


def test_an_unknown_field_inside_an_evidence_is_rejected(sample_store: dict[str, Any]) -> None:
    sample_store["evidences"][0]["notes"] = "not in the contract"
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(sample_store)


def test_error_records_are_recognised(sample_store: dict[str, Any]) -> None:
    store = EvidenceStore.model_validate(sample_store)
    assert not any(e.is_error for e in store.evidences)
    sample_store["evidences"].append(
        {
            "evidence_id": "ev-error-damage-left-side",
            "source_type": "image",
            "claim": "unreadable",
            "confidence": 0,
            "attributes": {"error_state": "low_quality"},
        }
    )
    with_error = EvidenceStore.model_validate(sample_store)
    assert [e.evidence_id for e in with_error.evidences if e.is_error] == [
        "ev-error-damage-left-side"
    ]
