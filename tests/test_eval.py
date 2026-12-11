"""Evaluation harness + generator guards (dev/test split hygiene, regression on easy scenarios)."""
import json

from eval.generate_claims import SCENARIOS, generate
from eval.run_eval import evaluate
from vericlaim.arbiter import decide
from vericlaim.pipeline import process_claim


def test_generator_is_deterministic_and_splits_differ(tmp_path):
    a = generate("dev", 11, 1, tmp_path / "a")
    b = generate("dev", 11, 1, tmp_path / "b")
    c = generate("test", 22, 1, tmp_path / "c")
    read = lambda p: (p / "claims.json").read_text(encoding="utf-8")
    assert read(a) == read(b) and read(a) != read(c)
    labels = json.loads((a / "expected-results.json").read_text(encoding="utf-8"))
    assert len(labels) == len(SCENARIOS) and {l["difficulty"] for l in labels} == {"easy", "hard"}


def test_official_split_is_perfect():
    m = evaluate("official")
    assert m["exact_match_pct"] == 100.0 and m["citations_valid_pct"] == 100.0 and m["wrong_automatic_decisions"] == 0


def test_easy_scenarios_never_regress(tmp_path):
    d = generate("dev", 11, 2, tmp_path)
    m = evaluate("dev", dataset=d)
    assert m["by_difficulty_exact_pct"]["easy"] == 100.0
    assert m["citations_valid_pct"] == 100.0  # no decision may carry an invalid citation
    assert m["by_scenario_exact_pct"]["no_damage_but_estimate"] == 100.0
    for key in ("fraud_triage", "route_confusion", "latency_ms", "cost_per_claim_eur", "score_sweep", "errors"):
        assert key in m


def test_medium_fraud_level_goes_to_fraud_review(env):
    _, store = process_claim(env["claims"]["CLM-SYN-001"], env["policies"], env["clauses"], env["ds"])
    store.fraud.level = "medium"
    d = decide(store, env["clauses"])
    assert d.route == "fraud_review" and d.decision == "undetermined"
