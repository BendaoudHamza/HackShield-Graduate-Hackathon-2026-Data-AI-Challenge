"""Evaluate decisions on the official cases and on documented perturbations.

    python -m tools.evaluate_claims [--repeats 5] [--output results]

Writes ``claims-evaluation.json``, ``example-decision.json`` and one draft
letter per official case in ``letters/`` to the output folder. The four official cases use the labels of
``data/synthetic-dataset/expected-results.json``. The perturbations are built
by the team on a temporary copy of the data; their expected outcome follows
the contract clauses and is written next to each case below, so it can be
discussed with the jury. The repository data is never modified.
"""

import argparse
import json
import math
from pathlib import Path
import shutil
import statistics
from tempfile import TemporaryDirectory
from time import perf_counter

from vericlaim.letter import draft_letter
from vericlaim.pipeline import analyze_claim


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATASET = DATA / "synthetic-dataset"
FAILED_STATUSES = {"missing", "invalid", "unreadable", "low_quality", "invalid_input"}


def _drop_estimate(data, claim):
    claim["attachments"] = [p for p in claim["attachments"] if not p.endswith(".txt")]


def _delete_estimate_file(data, claim):
    (data / "sample-claim" / "repair-estimate.txt").unlink()


def _date_before_policy(data, claim):
    claim["incident"]["date"] = "2025-12-15"


def _date_after_estimate(data, claim):
    claim["incident"]["date"] = "2026-11-20"


def _impossible_date(data, claim):
    claim["incident"]["date"] = "2026-13-45"


def _corrupt_image(data, claim):
    (data / "sample-claim" / "damage-left-side.svg").write_bytes(b"\x00 not an svg \xff")


def _front_impact(data, claim):
    claim["incident"]["description"] = "Front impact at low speed."


def _unknown_policy(data, claim):
    claim["policy_id"] = "POL-SYN-AUTO-999"


def _inflated_amount(data, claim):
    claim["estimated_amount_eur"] = 4000


PERTURBATIONS = [
    {
        "name": "devis-retire-du-dossier",
        "base": "CLM-SYN-001",
        "change": _drop_estimate,
        "description": "La déclaration ne référence plus le devis.",
        "expected": {"decision": "undetermined", "route": "human_review", "fraud_risk": "unknown", "clauses": ["C-03"]},
    },
    {
        "name": "devis-absent-du-disque",
        "base": "CLM-SYN-001",
        "change": _delete_estimate_file,
        "description": "Le devis est référencé mais le fichier a disparu.",
        "expected": {"decision": "undetermined", "route": "human_review", "fraud_risk": "unknown", "clauses": ["C-03"]},
    },
    {
        "name": "sinistre-avant-la-police",
        "base": "CLM-SYN-001",
        "change": _date_before_policy,
        "description": "Date de sinistre déplacée avant le début de la police.",
        "expected": {"decision": "not_covered", "route": "automatic", "fraud_risk": "low", "clauses": ["C-01"]},
    },
    {
        "name": "devis-anterieur-au-sinistre",
        "base": "CLM-SYN-001",
        "change": _date_after_estimate,
        "description": "Date de sinistre déplacée après la date du devis.",
        "expected": {"decision": "undetermined", "route": "fraud_review", "fraud_risk": "high", "clauses": ["C-04"]},
    },
    {
        "name": "date-impossible",
        "base": "CLM-SYN-001",
        "change": _impossible_date,
        "description": "Date de sinistre invalide (13e mois).",
        "expected": {"decision": "undetermined", "route": "human_review", "fraud_risk": "unknown", "clauses": []},
    },
    {
        "name": "image-illisible",
        "base": "CLM-SYN-001",
        "change": _corrupt_image,
        "description": "La seule photo du dossier est remplacée par des octets illisibles.",
        "expected": {"decision": "undetermined", "route": "human_review", "fraud_risk": "low", "clauses": ["C-03"]},
    },
    {
        "name": "zone-contradictoire",
        "base": "CLM-SYN-001",
        "change": _front_impact,
        "description": "La déclaration parle d'un choc avant, l'illustration et le devis d'un dommage latéral gauche.",
        "expected": {"decision": "undetermined", "route": "human_review", "fraud_risk": "low", "clauses": ["C-01"]},
    },
    {
        "name": "police-inconnue",
        "base": "CLM-SYN-001",
        "change": _unknown_policy,
        "description": "Le numéro de police n'existe pas.",
        "expected": {"decision": "undetermined", "route": "human_review", "fraud_risk": "unknown", "clauses": []},
    },
    {
        "name": "montant-declare-gonfle",
        "base": "CLM-SYN-001",
        "change": _inflated_amount,
        "description": "Montant déclaré de 4 000 EUR pour un devis de 1 850 EUR.",
        "expected": {"decision": "undetermined", "route": "fraud_review", "fraud_risk": "high", "clauses": ["C-04"]},
    },
]


def run_perturbation(case):
    """Run one perturbation on a temporary copy of the data."""
    with TemporaryDirectory() as temp:
        data = Path(temp) / "data"
        for folder in ("sample-claim", "synthetic-dataset"):
            shutil.copytree(DATA / folder, data / folder)
        dataset = data / "synthetic-dataset"
        claims_path = dataset / "claims.json"
        claims = json.loads(claims_path.read_text(encoding="utf-8"))
        claim = next(c for c in claims if c["claim_id"] == case["base"])
        case["change"](data, claim)
        claims_path.write_text(json.dumps(claims), encoding="utf-8")
        return analyze_claim(dataset, case["base"])


def check(result, expected):
    decision = result["decision"]
    evidence_ids = {e["evidence_id"] for e in result["evidence_store"]["evidences"]}
    checks = {
        "decision": decision["decision"] == expected["decision"],
        "route": decision["route"] == expected["route"],
        "fraud_risk": decision["fraud_risk"] == expected["fraud_risk"],
        "clauses": set(expected["clauses"]) <= set(decision["clause_ids"]),
        "citations_exist": bool(decision["citations"]) and set(decision["citations"]) <= evidence_ids,
    }
    return checks


def summarize(name, result, expected, checks, kind):
    decision = result["decision"]
    issues = [
        f'{e["evidence_id"]}: {e["attributes"]["status"]}'
        for e in result["evidence_store"]["evidences"]
        if e["attributes"].get("status") in FAILED_STATUSES
    ]
    return {
        "case": name,
        "kind": kind,
        "expected": expected,
        "observed": {
            "decision": decision["decision"],
            "route": decision["route"],
            "fraud_risk": decision["fraud_risk"],
            "fraud_score": decision["fraud_score"],
            "clauses": decision["clause_ids"],
        },
        "correct": all(checks.values()),
        "checks": checks,
        "step_issues": issues,
        "explanation": decision["explanation"],
    }


def percentile(values, q):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def evaluate(repeats=5):
    labels = json.loads((DATASET / "expected-results.json").read_text(encoding="utf-8"))
    cases, latencies, letters = [], [], {}
    example = None

    for label in labels:
        expected = {
            "decision": label["coverage_decision"], "route": label["route"],
            "fraud_risk": label["fraud_risk"], "clauses": label["required_citations"],
        }
        for _ in range(repeats):
            start = perf_counter()
            result = analyze_claim(DATASET, label["claim_id"])
            latencies.append((perf_counter() - start) * 1000)
        if label["claim_id"] == "CLM-SYN-001":
            example = result["decision"]
        letters[label["claim_id"]] = draft_letter(result)
        cases.append(summarize(label["claim_id"], result, expected, check(result, expected), "official"))

    for case in PERTURBATIONS:
        result = run_perturbation(case)
        cases.append(summarize(case["name"], result, case["expected"], check(result, case["expected"]), "perturbation"))

    def rate(selected, key):
        return round(sum(1 for c in selected if key(c)) / len(selected), 3) if selected else None

    official = [c for c in cases if c["kind"] == "official"]
    perturbed = [c for c in cases if c["kind"] == "perturbation"]
    confusion = {"true_positive": 0, "false_positive": 0, "false_negative": 0, "true_negative": 0}
    for c in cases:
        expected_fraud = c["expected"]["route"] == "fraud_review"
        observed_fraud = c["observed"]["route"] == "fraud_review"
        key = ("true_" if expected_fraud == observed_fraud else "false_") + ("positive" if observed_fraud else "negative")
        confusion[key] += 1

    report = {
        "official_correct": sum(c["correct"] for c in official),
        "official_total": len(official),
        "perturbations_correct": sum(c["correct"] for c in perturbed),
        "perturbations_total": len(perturbed),
        "route_accuracy": rate(cases, lambda c: c["checks"]["route"]),
        "review_rate": rate(cases, lambda c: c["observed"]["route"] != "automatic"),
        "valid_citation_rate": rate(cases, lambda c: c["checks"]["citations_exist"]),
        "fraud_review_confusion": confusion,
        "fraud_review_threshold": 0.5,
        "latency_ms": {
            "runs": len(latencies),
            "mean": round(statistics.mean(latencies), 1),
            "p95": round(percentile(latencies, 0.95), 1),
            "note": "Cas officiels, devis texte, sans OCR, sur la machine de l'équipe.",
        },
        "external_calls": 0,
        "labels_note": "Les attendus des perturbations sont fixés par l'équipe d'après les clauses du contrat, pas par les organisateurs.",
        "cases": cases,
    }
    return report, example, letters


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    args = parser.parse_args(argv)
    report, example, letters = evaluate(max(1, args.repeats))
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "letters").mkdir(exist_ok=True)
    for claim_id, letter in letters.items():
        (args.output / "letters" / f"{claim_id}.txt").write_text(letter, encoding="utf-8")
    (args.output / "claims-evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "example-decision.json").write_text(json.dumps(example, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f'Cas officiels : {report["official_correct"]}/{report["official_total"]}')
    print(f'Perturbations : {report["perturbations_correct"]}/{report["perturbations_total"]}')
    print(f'Citations valides : {report["valid_citation_rate"]:.0%}')
    print(f'Latence : moyenne {report["latency_ms"]["mean"]} ms, p95 {report["latency_ms"]["p95"]} ms')
    for case in report["cases"]:
        mark = "OK " if case["correct"] else "ECART"
        print(f'  {mark} {case["case"]:<28} {case["observed"]["route"]:<13} {case["observed"]["decision"]}')
    return 0 if all(c["correct"] for c in report["cases"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
