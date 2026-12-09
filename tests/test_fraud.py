"""Fraud rules: explainable, cited, and measured on a separate test set."""

from pathlib import Path
import unittest

from tools.fraud_benchmark import generate, metrics, run
from vericlaim.fraud import assess_fraud
from vericlaim.pipeline import analyze_claim


DATASET = Path(__file__).resolve().parent.parent / "data" / "synthetic-dataset"


def facts(incident_date="2026-11-20", estimate_date="2026-11-22", declared=1850, estimated=1850,
          description="Lateral impact while parking.", zone="portiere avant gauche",
          policy_from="2026-01-01", incident_type="collision"):
    def ev(identifier, attributes):
        return {"evidence_id": identifier, "attributes": attributes}
    return [
        ev("ev-form-incident", {"incident_type": incident_type, "incident_date": incident_date,
                                "description": description}),
        ev("ev-form-estimated-amount", {"amount_eur": declared}),
        ev("ev-doc-repair-estimate", {"estimate_date": estimate_date, "amount_eur": estimated,
                                      "damage_zone": zone}),
        ev("ev-policy-terms", {"effective_from": policy_from}),
    ]


def fired(result):
    return [r["rule_id"] for r in result["rules"] if r["fired"]]


class FraudRuleTests(unittest.TestCase):
    def test_consistent_claim_keeps_the_base_score(self):
        result = assess_fraud(facts())
        self.assertEqual(result["score"], 0.1)
        self.assertEqual(result["signals"], [])

    def test_each_contradiction_alone_reaches_review(self):
        cases = {
            "estimate_before_incident": facts(estimate_date="2026-11-10"),
            "amount_gap": facts(declared=4000),
            "zone_mismatch": facts(description="Front impact at low speed.", zone="pare-chocs arriere"),
        }
        for rule_id, evidence in cases.items():
            with self.subTest(rule=rule_id):
                result = assess_fraud(evidence)
                self.assertEqual(fired(result), [rule_id])
                self.assertEqual(result["score"], 0.5)
                rule = next(r for r in result["rules"] if r["rule_id"] == rule_id)
                self.assertTrue(rule["reason"])
                self.assertTrue(rule["evidence_ids"])

    def test_zero_declared_amount_means_not_given(self):
        self.assertEqual(fired(assess_fraud(facts(declared=0))), [])

    def test_amounts_with_cents_are_written_in_french(self):
        result = assess_fraud(facts(declared=4000, estimated=1850.5))
        self.assertIn("1 850,50 EUR", result["signals"][0])

    def test_recent_policy_alone_stays_below_review(self):
        result = assess_fraud(facts(policy_from="2026-11-10"))
        self.assertEqual(fired(result), ["recent_policy"])
        self.assertEqual(result["score"], 0.3)
        self.assertIn("10 jours", result["signals"][0])
        self.assertEqual(result["issues"], [])

    def test_compatible_or_unknown_zones_do_not_fire(self):
        self.assertEqual(fired(assess_fraud(facts(description="Front impact.", zone="aile avant gauche"))), [])
        self.assertEqual(fired(assess_fraud(facts(description="Accident on the way to work."))), [])

    def test_signals_only_count_for_collisions(self):
        result = assess_fraud(facts(estimate_date="2026-11-10", incident_type="mechanical_failure"))
        self.assertEqual(result["score"], 0.1)
        self.assertEqual(result["signals"], [])
        self.assertEqual(len(result["issues"]), 1)

    def test_official_claim_003_cites_both_contradictions(self):
        store = analyze_claim(DATASET, "CLM-SYN-003")["evidence_store"]
        self.assertEqual(store["fraud"]["score"], 0.9)
        self.assertEqual(
            [r["rule_id"] for r in store["fraud"]["rules"] if r["fired"]],
            ["estimate_before_incident", "amount_gap"],
        )
        self.assertIn("9 800 EUR", " ".join(store["fraud"]["signals"]))

    def test_official_claim_001_has_no_signal(self):
        store = analyze_claim(DATASET, "CLM-SYN-001")["evidence_store"]
        self.assertEqual(store["fraud"]["score"], 0.1)
        self.assertFalse(any(r["fired"] for r in store["fraud"]["rules"]))


class FraudBenchmarkTests(unittest.TestCase):
    def test_generation_is_reproducible_and_seeds_differ(self):
        self.assertEqual(generate(20, 11), generate(20, 11))
        self.assertNotEqual(
            [c["scenario"] for c in generate(20, 11)],
            [c["scenario"] for c in generate(20, 29)],
        )

    def test_small_benchmark_runs_through_the_pipeline(self):
        outcomes = run(generate(30, 5))
        self.assertEqual(len(outcomes), 30)
        for outcome in outcomes:
            self.assertEqual(outcome["route"] == "fraud_review", outcome["score"] >= 0.5)
        result = metrics(outcomes, 0.5)
        self.assertEqual(sum(result["confusion"].values()), 30)
        self.assertTrue(0 <= result["precision"] <= 1 and 0 <= result["recall"] <= 1)


if __name__ == "__main__":
    unittest.main()
