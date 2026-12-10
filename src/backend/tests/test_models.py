"""Models other than the EvidenceStore, and guards against drift from the starter and the database.

- Finding and Result enforce the invariants of docs/CONTRACT.md.
- The enum values equal the official vocabulary (expected-results.json) and db/schema.sql.
- Result is a superset of the example in RESULTS_EXPECTATIONS.md (starter files are only read).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from models import (
    ClauseHit,
    CoverageDecision,
    ErrorState,
    Finding,
    FraudRisk,
    Result,
    ReviewPacket,
    Route,
)


def _finding(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "code": "DATE_ORDER",
        "kind": "contradiction",
        "message": "estimate dated before the incident",
        "evidence_ids": ["ev-pdf-estimate-date", "ev-form-incident-date"],
        "affects_payment": True,
    }
    return base | overrides


def _result(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "claim_id": "CLM-SYN-001",
        "decision": "covered",
        "coverage_decision": "covered",
        "route": "automatic",
        "fraud_score": 0.0,
        "fraud_risk": "low",
        "fraud_signals": [],
        "eligible_amount_eur": 1550,
        "citations": ["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"],
        "confidence": 0.91,
        "needs_human_review": False,
        "explanation": "Collision covered.",
    }
    return base | overrides


def _packet() -> dict[str, Any]:
    return {"reasons": ["contradiction"], "findings": [_finding()], "signals": [], "missing": []}


# --- Finding -------------------------------------------------------------------------------------


def test_finding_accepts_a_valid_contradiction() -> None:
    assert Finding.model_validate(_finding()).code == "DATE_ORDER"


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "missing"},  # DATE_ORDER is a contradiction
        {
            "code": "MISSING_IMAGE",
            "kind": "missing",
            "affects_payment": True,
        },  # only contradictions
        {"code": "MADE_UP_CODE"},
        {"evidence_ids": ["not-an-evidence-id"]},
    ],
    ids=["kind-mismatch", "missing-affects-payment", "unknown-code", "bad-evidence-id"],
)
def test_finding_rejects_contract_violations(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Finding.model_validate(_finding(**bad))


# --- Result --------------------------------------------------------------------------------------


def test_result_accepts_an_automatic_covered_result() -> None:
    result = Result.model_validate(_result())
    assert result.review_packet is None
    assert not result.needs_human_review


def test_result_accepts_a_fraud_review_result_with_its_packet() -> None:
    result = Result.model_validate(
        _result(
            decision="undetermined",
            coverage_decision="undetermined",
            route="fraud_review",
            fraud_risk="high",
            fraud_score=0.9,
            eligible_amount_eur=0,
            needs_human_review=True,
            review_packet=_packet(),
        )
    )
    assert isinstance(result.review_packet, ReviewPacket)


@pytest.mark.parametrize(
    "bad",
    [
        {"decision": "not_covered"},  # decision and coverage_decision differ
        {"needs_human_review": True},  # automatic route but flagged for review
        {"review_packet": _packet()},  # automatic route must not carry a packet
        {"route": "human_review", "needs_human_review": True},  # review route without a packet
        {"citations": ["made up"]},
        {"fraud_score": 1.2},
        {"eligible_amount_eur": -1},
        {"error_state": "made_up_state"},
    ],
    ids=[
        "decision-differs",
        "flag-without-review",
        "packet-on-automatic",
        "no-packet-on-review",
        "bad-citation",
        "score-above-one",
        "negative-amount",
        "unknown-error-state",
    ],
)
def test_result_rejects_contract_violations(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Result.model_validate(_result(**bad))


def test_clause_hit_keeps_the_real_clause_id() -> None:
    hit = ClauseHit(
        clause_id="C-02",
        text="Mechanical failure without an insured collision is excluded.",
        source_ref="auto-policy-synthetic.md:12",
        score=0,
        source="rule",
    )
    assert hit.clause_id == "C-02"
    with pytest.raises(ValidationError):
        ClauseHit(clause_id="clause 2", text="x", source_ref="f:1", score=0, source="rule")


# --- Drift guards: starter files and the database ------------------------------------------


def test_vocabularies_match_expected_results(repo_root: Path) -> None:
    cases = json.loads(
        (repo_root / "data/synthetic-dataset/expected-results.json").read_text("utf-8")
    )
    assert len(cases) == 4
    for case in cases:
        TypeAdapter(CoverageDecision).validate_python(case["coverage_decision"])
        TypeAdapter(Route).validate_python(case["route"])
        TypeAdapter(FraudRisk).validate_python(case["fraud_risk"])


def test_result_is_a_superset_of_the_starter_example(repo_root: Path) -> None:
    text = (repo_root / "RESULTS_EXPECTATIONS.md").read_text("utf-8")
    block = re.search(r"```json\n(.*?)\n```", text, re.S)
    assert block, "the example in RESULTS_EXPECTATIONS.md moved"
    example = json.loads(block.group(1))
    assert set(example) <= set(Result.model_fields)
    # the example omits the two fields we add; with them it must validate as a Result
    Result.model_validate(example | {"coverage_decision": "covered", "fraud_risk": "low"})


def _sql_enum(sql: str, column: str) -> set[str]:
    match = re.search(rf"\b{column}\s+IN\s*\(([^)]*)\)", sql)
    assert match, f"no CHECK list for {column} in db/schema.sql"
    return set(re.findall(r"'([^']+)'", match.group(1)))


@pytest.mark.parametrize(
    ("column", "literal"),
    [
        ("coverage_decision", CoverageDecision),
        ("route", Route),
        ("fraud_risk", FraudRisk),
        ("error_state", ErrorState),
    ],
)
def test_model_enums_match_the_database_checks(repo_root: Path, column: str, literal: Any) -> None:
    sql = (repo_root / "db" / "schema.sql").read_text("utf-8")
    assert _sql_enum(sql, column) == set(get_args(literal))
