"""Measure the fraud-review rules on generated, labelled synthetic claims.

    python -m tools.fraud_benchmark [--tuning 120] [--test 240] [--output results]

Claims are generated from *scenarios*, not from the rules: some honest
scenarios are expected to trigger a rule (a policyholder's rough estimate, a
garage's date typo, a brand-new policy) and some fraud scenarios are built to
stay invisible (a consistent fake estimate, a small inflation). The label is
the scenario's intent, so the measure is not circular.

Two sets are generated with different seeds:

* the tuning set chooses the review threshold among a few candidates;
* the test set is scored once, with that threshold.

Every claim runs through the real pipeline (claims.json, policies.json,
contract and text estimates written to a temporary folder). Nothing in the
repository is modified. Writes ``fraud-benchmark.json``.
"""

import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import random
import shutil
from tempfile import TemporaryDirectory

from vericlaim.decision import FRAUD_REVIEW_THRESHOLD
from vericlaim.pipeline import analyze_claim


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
TUNING_SEED, TEST_SEED = 11, 29
THRESHOLDS = [0.3, 0.5, 0.7, 0.9]

# (declared description, estimate zone) pairs that agree with each other.
ZONES = [
    ("Front impact at low speed.", "pare-chocs avant et capot"),
    ("Rear-end collision in traffic.", "pare-chocs arriere et hayon"),
    ("Lateral impact while parking.", "portiere avant gauche"),
    ("Scraped the right side against a pillar.", "portiere arriere droite"),
]


def _base(rng):
    incident = date(2026, 7, 1) + timedelta(days=rng.randrange(150))
    description, zone = rng.choice(ZONES)
    amount = rng.randrange(400, 6000, 10)
    return {
        "incident": incident,
        "policy_from": date(2026, 1, 1) - timedelta(days=rng.randrange(400)),
        "description": description,
        "estimate_zone": zone,
        "estimate_amount": amount,
        "declared_amount": round(amount * rng.uniform(0.92, 1.08), -1),
        "estimate_date": incident + timedelta(days=rng.randrange(1, 12)),
    }


def honest_normal(c, rng):
    return c


def honest_rough_estimate(c, rng):
    c["declared_amount"] = round(c["estimate_amount"] * rng.uniform(1.2, 2.2), -2)
    return c


def honest_new_policy(c, rng):
    c["policy_from"] = c["incident"] - timedelta(days=rng.randrange(2, 30))
    return c


def honest_date_typo(c, rng):
    c["estimate_date"] = c["incident"] - timedelta(days=rng.randrange(1, 3))
    return c


def honest_vague_description(c, rng):
    c["description"] = rng.choice(["Damage found in the car park.", "Accident on the way to work."])
    return c


def fraud_predated_estimate(c, rng):
    c["estimate_date"] = c["incident"] - timedelta(days=rng.randrange(5, 60))
    return c


def fraud_inflated(c, rng):
    c["declared_amount"] = round(c["estimate_amount"] * rng.uniform(1.1, 3.0), -1)
    return c


def fraud_other_zone(c, rng):
    c["estimate_zone"] = rng.choice([z for d, z in ZONES if d != c["description"]])
    return c


def fraud_preexisting_damage(c, rng):
    c["policy_from"] = c["incident"] - timedelta(days=rng.randrange(2, 21))
    return c


def fraud_consistent_fake(c, rng):
    return c


# name, is_fraud, relative weight, builder
SCENARIOS = [
    ("honest_normal", False, 45, honest_normal),
    ("honest_rough_estimate", False, 8, honest_rough_estimate),
    ("honest_new_policy", False, 7, honest_new_policy),
    ("honest_date_typo", False, 3, honest_date_typo),
    ("honest_vague_description", False, 4, honest_vague_description),
    ("fraud_predated_estimate", True, 8, fraud_predated_estimate),
    ("fraud_inflated", True, 8, fraud_inflated),
    ("fraud_other_zone", True, 6, fraud_other_zone),
    ("fraud_preexisting_damage", True, 6, fraud_preexisting_damage),
    ("fraud_consistent_fake", True, 5, fraud_consistent_fake),
]


def generate(n, seed):
    rng = random.Random(seed)
    weights = [s[2] for s in SCENARIOS]
    cases = []
    for index in range(n):
        name, is_fraud, _, build = rng.choices(SCENARIOS, weights)[0]
        case = build(_base(rng), rng)
        case.update(claim_id=f"BENCH-{seed}-{index:04d}", scenario=name, is_fraud=is_fraud)
        cases.append(case)
    return cases


def run(cases):
    """Run every generated claim through the pipeline; return score and route per claim."""
    with TemporaryDirectory() as temp:
        dataset = Path(temp) / "bench"
        (dataset / "contracts").mkdir(parents=True)
        (dataset / "estimates").mkdir()
        shutil.copyfile(CONTRACT, dataset / "contracts" / CONTRACT.name)
        claims, policies = [], []
        for c in cases:
            estimate = f"estimates/{c['claim_id']}.txt"
            (dataset / estimate).write_text(
                "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\n"
                f"Zone: {c['estimate_zone']}\n"
                f"Montant total TTC: {int(c['estimate_amount'])} EUR\n"
                f"Date du devis: {c['estimate_date'].isoformat()}\n",
                encoding="utf-8",
            )
            policy_id = "POL-" + c["claim_id"]
            policies.append({
                "policy_id": policy_id, "product": "auto-bench",
                "effective_from": c["policy_from"].isoformat(), "effective_to": "2026-12-31",
                "coverage": ["collision_damage"], "deductible_eur": 300,
            })
            claims.append({
                "claim_id": c["claim_id"], "policy_id": policy_id,
                "incident": {"date": c["incident"].isoformat(), "type": "collision",
                             "description": c["description"]},
                "estimated_amount_eur": int(c["declared_amount"]),
                "attachments": [estimate], "reported_by": "policyholder",
            })
        (dataset / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
        (dataset / "policies.json").write_text(json.dumps(policies), encoding="utf-8")

        outcomes = []
        for c in cases:
            result = analyze_claim(dataset, c["claim_id"])
            fraud = result["evidence_store"]["fraud"]
            outcomes.append({
                "claim_id": c["claim_id"],
                "scenario": c["scenario"],
                "is_fraud": c["is_fraud"],
                "score": fraud["score"],
                "route": result["decision"]["route"],
                "rules": [r["rule_id"] for r in fraud["rules"] if r["fired"]],
                "signals": fraud["signals"],
            })
        return outcomes


def metrics(outcomes, threshold):
    tp = sum(o["is_fraud"] and o["score"] >= threshold for o in outcomes)
    fp = sum(not o["is_fraud"] and o["score"] >= threshold for o in outcomes)
    fn = sum(o["is_fraud"] and o["score"] < threshold for o in outcomes)
    tn = len(outcomes) - tp - fp - fn
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "threshold": threshold,
        "confusion": {"true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn},
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "false_positive_rate": round(fp / (fp + tn), 3) if fp + tn else 0.0,
        "review_rate": round((tp + fp) / len(outcomes), 3),
    }


def choose_threshold(outcomes):
    """Best F1 on the tuning set; on a tie keep the higher threshold (fewer false alarms)."""
    candidates = [metrics(outcomes, t) for t in THRESHOLDS]
    best = max(candidates, key=lambda m: (m["f1"], m["threshold"]))
    return best["threshold"], candidates


def per_scenario(outcomes, threshold):
    table = {}
    for name, is_fraud, _, _ in SCENARIOS:
        rows = [o for o in outcomes if o["scenario"] == name]
        flagged = sum(o["score"] >= threshold for o in rows)
        table[name] = {"is_fraud": is_fraud, "count": len(rows), "sent_to_fraud_review": flagged}
    return table


def score_distribution(outcomes):
    distribution = {"fraud": {}, "honest": {}}
    for o in outcomes:
        bucket = distribution["fraud" if o["is_fraud"] else "honest"]
        key = f"{o['score']:.2f}"
        bucket[key] = bucket.get(key, 0) + 1
    return {k: dict(sorted(v.items())) for k, v in distribution.items()}


def examples(outcomes, threshold, kind, limit=3):
    if kind == "false_positive":
        rows = [o for o in outcomes if not o["is_fraud"] and o["score"] >= threshold]
    else:
        rows = [o for o in outcomes if o["is_fraud"] and o["score"] < threshold]
    seen, picked = set(), []
    for o in rows:
        if o["scenario"] not in seen:
            seen.add(o["scenario"])
            picked.append({k: o[k] for k in ("claim_id", "scenario", "score", "signals")})
        if len(picked) >= limit:
            break
    return picked


def benchmark(n_tuning=120, n_test=240):
    tuning = run(generate(n_tuning, TUNING_SEED))
    threshold, candidates = choose_threshold(tuning)
    test = run(generate(n_test, TEST_SEED))

    def operating_point(t):
        return {
            **metrics(test, t),
            "per_scenario": per_scenario(test, t),
            "false_positive_examples": examples(test, t, "false_positive"),
            "false_negative_examples": examples(test, t, "false_negative"),
        }

    return {
        "protocol": (
            "Scénarios synthétiques étiquetés par leur intention. Seuil choisi sur l'ensemble de réglage "
            "(meilleur F1, égalité départagée par le seuil le plus haut), puis mesuré une seule fois sur "
            "l'ensemble de test, généré avec une autre graine. Le seuil utilisé par le pipeline est "
            "mesuré sur le même ensemble de test pour comparaison."
        ),
        "tuning": {"size": len(tuning), "seed": TUNING_SEED, "candidates": candidates, "chosen_threshold": threshold},
        "test": {
            "size": len(test),
            "seed": TEST_SEED,
            "fraud_share": round(sum(o["is_fraud"] for o in test) / len(test), 3),
            "score_distribution": score_distribution(test),
            "pipeline_threshold": FRAUD_REVIEW_THRESHOLD,
            "pipeline_routes_match_threshold": all(
                (o["route"] == "fraud_review") == (o["score"] >= FRAUD_REVIEW_THRESHOLD) for o in test
            ),
            "at_tuned_threshold": operating_point(threshold),
            "at_pipeline_threshold": operating_point(FRAUD_REVIEW_THRESHOLD),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tuning", type=int, default=120)
    parser.add_argument("--test", type=int, default=240)
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    args = parser.parse_args(argv)
    report = benchmark(args.tuning, args.test)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "fraud-benchmark.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    tuning, test = report["tuning"], report["test"]
    print(f"Réglage ({tuning['size']} dossiers) :")
    for m in tuning["candidates"]:
        print(f"  seuil {m['threshold']:.1f} : précision {m['precision']:.2f}, rappel {m['recall']:.2f}, F1 {m['f1']:.2f}")
    print(f"Seuil retenu par le réglage : {tuning['chosen_threshold']}")
    print(f"Test ({test['size']} dossiers, {test['fraud_share']:.0%} de fraudes) :")
    for label, key in (("seuil du réglage", "at_tuned_threshold"), ("seuil du pipeline", "at_pipeline_threshold")):
        point = test[key]
        c = point["confusion"]
        print(f"  {label} {point['threshold']} : précision {point['precision']:.2f}, rappel {point['recall']:.2f}, "
              f"F1 {point['f1']:.2f}, faux positifs {point['false_positive_rate']:.0%} des honnêtes "
              f"(VP {c['true_positive']} FP {c['false_positive']} FN {c['false_negative']} VN {c['true_negative']})")
    print("  Par scénario, envoyés en revue fraude / total (seuil du pipeline) :")
    for name, row in test["at_pipeline_threshold"]["per_scenario"].items():
        print(f"    {name:<26} {row['sent_to_fraud_review']:>3} / {row['count']}")
    print(f"  Routes du pipeline cohérentes avec le seuil : {test['pipeline_routes_match_threshold']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
