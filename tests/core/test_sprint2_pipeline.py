import json
from pathlib import Path

from backend.core.synthetic_pipeline import run_official_cases
from backend.evidence.validators import validate_against_official_schema


ROOT = Path(__file__).resolve().parents[2]


def test_official_cases_match_development_labels_without_claim_id_rules() -> None:
    expected = {item["claim_id"]: item for item in json.loads((ROOT / "data/synthetic-dataset/expected-results.json").read_text(encoding="utf-8"))}
    actual = run_official_cases()
    for claim_id, (store, decision) in actual.items():
        validate_against_official_schema(store)
        assert decision.decision.value == expected[claim_id]["coverage_decision"]
        assert decision.route.value == expected[claim_id]["route"]
        if claim_id == "CLM-SYN-002":
            assert decision.fraud_score is None
        assert set(expected[claim_id]["required_citations"]) <= set(decision.citations)


def test_suspicious_case_exposes_deterministic_signals() -> None:
    store, decision = run_official_cases()["CLM-SYN-003"]
    assert store.consistency.status.value == "inconsistent"
    assert set(decision.fraud_signals) == {"estimate_before_incident", "material_amount_mismatch"}
