"""Tests of ``vericlaim.schemas`` against the real starter-kit data files and the JSON Schema."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from vericlaim.config import REPO_ROOT
from vericlaim.schemas import (
    Claim,
    ClaimResult,
    ClaimTrace,
    ConsistencyStatus,
    ContractViolationError,
    Decision,
    EvidenceStore,
    ExpectedResult,
    LLMUsage,
    Policy,
    SourceType,
    TraceStep,
    assert_conforms,
    contract_errors,
)

SAMPLE_DIR = REPO_ROOT / "data" / "sample-claim"
SYNTH_DIR = REPO_ROOT / "data" / "synthetic-dataset"
SCHEMA_PATH = REPO_ROOT / "contracts" / "evidence-store.schema.json"


def _load(path: Path) -> Any:
    """Read a UTF-8 JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def expected_store() -> dict[str, Any]:
    """The organizers' expected EvidenceStore for the sample claim."""
    return _load(SAMPLE_DIR / "expected-evidence-store.json")


def _decision(**overrides: Any) -> Decision:
    """Build a valid decision for CLM-DEMO-001, with optional overrides."""
    data: dict[str, Any] = {
        "claim_id": "CLM-DEMO-001",
        "coverage_decision": "covered",
        "route": "automatic",
        "fraud_risk": "low",
        "statements": [
            {"text": "Collision cover active.", "evidence_ids": ["ev-policy-collision-coverage"]},
            {"text": "Estimate is 1850 EUR.", "evidence_ids": ["ev-pdf-estimate-amount"]},
        ],
        "clause_ids": ["C-01", "C-05"],
        "eligible_amount_eur": 1550,
        "confidence": 0.9,
    }
    data.update(overrides)
    return Decision.model_validate(data)


# --- Drift guard: our vocabularies == the official JSON Schema -------------------------------


def test_vocabularies_match_official_schema() -> None:
    """``SourceType`` and ``ConsistencyStatus`` enums equal those of the JSON Schema."""
    schema = _load(SCHEMA_PATH)
    evidence_props = schema["properties"]["evidences"]["items"]["properties"]
    assert set(get_args(SourceType)) == set(evidence_props["source_type"]["enum"])
    consistency_props = schema["properties"]["consistency"]["properties"]
    assert set(get_args(ConsistencyStatus)) == set(consistency_props["status"]["enum"])


# --- Claims -------------------------------------------------------------------------------------


def test_sample_claim_is_parsed() -> None:
    """``data/sample-claim/claim.json`` converts to a canonical claim."""
    claim = Claim.from_sample(_load(SAMPLE_DIR / "claim.json"), source_dir=SAMPLE_DIR)
    assert claim.claim_id == "CLM-DEMO-001"
    assert claim.incident.date == date(2026, 11, 17)
    assert claim.estimated_amount_eur == 1850
    assert claim.policy is not None and claim.policy.deductible_eur == 300
    assert [a.declared_type for a in claim.attachments] == ["image", "image", "image", "pdf"]
    assert all(p.is_file() for p in claim.attachment_paths())


def test_synthetic_claims_are_parsed_with_their_policy() -> None:
    """The 4 synthetic claims convert and get their policy attached."""
    policies = _load(SYNTH_DIR / "policies.json")
    claims = [
        Claim.from_synthetic(r, policies, source_dir=SYNTH_DIR)
        for r in _load(SYNTH_DIR / "claims.json")
    ]
    assert [c.claim_id for c in claims] == [f"CLM-SYN-00{i}" for i in range(1, 5)]
    for c in claims:
        assert c.policy is not None and c.policy.policy_id == c.policy_id
        assert all(p.is_file() for p in c.attachment_paths())
    assert claims[3].incident.type == "mechanical_failure"
    assert "collision_damage" not in claims[3].policy.coverage  # type: ignore[union-attr]


def test_unknown_policy_gives_none() -> None:
    """A claim referring to an unknown policy is kept, with ``policy=None`` for intake to flag."""
    record = _load(SYNTH_DIR / "claims.json")[0] | {"policy_id": "POL-UNKNOWN"}
    claim = Claim.from_synthetic(record, _load(SYNTH_DIR / "policies.json"))
    assert claim.policy is None


def test_claim_rejects_missing_description_and_negative_amount() -> None:
    """Invalid input data raises a ``ValidationError``."""
    record = _load(SYNTH_DIR / "claims.json")[0]
    with pytest.raises(ValidationError):
        Claim.from_synthetic(record | {"estimated_amount_eur": -5})
    bad_incident = record["incident"] | {"description": "   "}
    with pytest.raises(ValidationError):
        Claim.from_synthetic(record | {"incident": bad_incident})


def test_policy_period() -> None:
    """Policy period checks: ordering and activity on a given day."""
    policy = Policy.model_validate(_load(SYNTH_DIR / "policies.json")[2])
    assert policy.is_active_on(date(2026, 11, 25)) is True
    assert policy.is_active_on(date(2026, 5, 31)) is False
    with pytest.raises(ValidationError):
        Policy.model_validate(
            {
                "policy_id": "P",
                "deductible_eur": 0,
                "effective_from": "2026-12-31",
                "effective_to": "2026-01-01",
            }
        )


# --- EvidenceStore ------------------------------------------------------------------------------


def test_expected_evidence_store_round_trip(expected_store: dict[str, Any]) -> None:
    """The organizers' EvidenceStore parses, and our export conforms to the JSON Schema."""
    store = EvidenceStore.model_validate(expected_store)
    assert len(store.evidences) == 6
    assert "ev-pdf-estimate-amount" in store.ids
    assert store.get("ev-pdf-estimate-amount").attributes["amount_eur"] == 1850  # type: ignore[union-attr]
    assert len(store.by_source("image")) == 3
    exported = store.to_contract_dict()
    assert contract_errors(exported) == []
    assert exported == expected_store


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("evidences", 0, "evidence_id"), "EV_BAD"),
        (("evidences", 0, "confidence"), 1.5),
        (("evidences", 0, "source_type"), "video"),
        (("fraud", "score"), -0.1),
        (("consistency", "status"), "unknown"),
    ],
)
def test_invalid_store_is_rejected_by_both_validators(
    expected_store: dict[str, Any], path: tuple[Any, ...], value: Any
) -> None:
    """Each invalid value is rejected by Pydantic **and** by the JSON Schema."""
    target: Any = expected_store
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(expected_store)
    with pytest.raises(ContractViolationError) as exc:
        assert_conforms(expected_store)
    assert exc.value.errors


def test_duplicate_evidence_ids_are_rejected(expected_store: dict[str, Any]) -> None:
    """Two evidences with the same id would make citations ambiguous."""
    expected_store["evidences"].append(dict(expected_store["evidences"][0]))
    with pytest.raises(ValidationError, match="duplicate evidence_id"):
        EvidenceStore.model_validate(expected_store)


def test_unknown_field_is_rejected(expected_store: dict[str, Any]) -> None:
    """Strict models refuse hallucinated fields (e.g. from an LLM)."""
    expected_store["evidences"][0]["verdict"] = "fraud"
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(expected_store)


def test_non_consistent_status_requires_issues(expected_store: dict[str, Any]) -> None:
    """``ambiguous``/``inconsistent`` must be explained by at least one issue."""
    expected_store["consistency"] = {"status": "inconsistent", "issues": []}
    with pytest.raises(ValidationError, match="requires at least one issue"):
        EvidenceStore.model_validate(expected_store)


# --- Decision, expected results -----------------------------------------------------------------


def test_decision_citations(expected_store: dict[str, Any]) -> None:
    """Valid citations give no unknown id; a fake id is detected."""
    store = EvidenceStore.model_validate(expected_store)
    assert _decision().unknown_evidence_ids(store) == set()
    fake = _decision(statements=[{"text": "x", "evidence_ids": ["ev-does-not-exist"]}])
    assert fake.unknown_evidence_ids(store) == {"ev-does-not-exist"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"statements": []},
        {"statements": [{"text": "no citation", "evidence_ids": []}]},
        {"clause_ids": ["clause-1"]},
        {"coverage_decision": "undetermined", "eligible_amount_eur": None},
        {"coverage_decision": "not_covered"},
        {"confidence": 2},
    ],
)
def test_invalid_decisions_are_rejected(overrides: dict[str, Any]) -> None:
    """Uncited statements, bad clause ids and inconsistent decisions are rejected."""
    with pytest.raises(ValidationError):
        _decision(**overrides)


def test_expected_results_are_parsed() -> None:
    """The 4 ground-truth labels parse and match the documented table."""
    labels = [ExpectedResult.model_validate(r) for r in _load(SYNTH_DIR / "expected-results.json")]
    table = {r.claim_id: (r.coverage_decision, r.route, r.required_citations) for r in labels}
    assert table == {
        "CLM-SYN-001": ("covered", "automatic", ["C-01", "C-05"]),
        "CLM-SYN-002": ("undetermined", "human_review", ["C-03"]),
        "CLM-SYN-003": ("undetermined", "fraud_review", ["C-01", "C-04"]),
        "CLM-SYN-004": ("not_covered", "automatic", ["C-02"]),
    }


# --- Trace, result ------------------------------------------------------------------------------


def test_trace_totals_and_result(expected_store: dict[str, Any]) -> None:
    """Trace totals add up; the result exposes the decision route."""
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    trace = ClaimTrace(
        trace_id="tr-1",
        claim_id="CLM-DEMO-001",
        started_at=t0,
        finished_at=t0 + timedelta(milliseconds=1500),
        steps=[
            TraceStep(
                name="agent.form",
                status="ok",
                started_at=t0,
                latency_ms=400,
                usage=LLMUsage(model="m", prompt_tokens=100, completion_tokens=20, cost_usd=0.001),
            ),
            TraceStep(
                name="agent.image",
                status="timeout",
                started_at=t0,
                latency_ms=1000,
                used_fallback=True,
                error_state="extraction_failed",
                message="timeout after 1s",
            ),
        ],
    )
    assert trace.duration_ms == pytest.approx(1500)
    assert trace.total_tokens == 120
    assert trace.total_cost_usd == pytest.approx(0.001)
    assert trace.used_fallback is True
    assert trace.error_states == ["extraction_failed"]

    store = EvidenceStore.model_validate(expected_store)
    assert ClaimResult(claim_id="CLM-DEMO-001", trace=trace).final_route == "human_review"
    result = ClaimResult(
        claim_id="CLM-DEMO-001", evidence_store=store, decision=_decision(), trace=trace
    )
    assert result.final_route == "automatic"
    assert ClaimResult.model_validate_json(result.model_dump_json()) == result


def test_failed_step_requires_message() -> None:
    """A failed step without explanation is not observable enough and is rejected."""
    with pytest.raises(ValidationError):
        TraceStep(name="agent.x", status="failed", started_at=datetime.now(UTC), latency_ms=1)
