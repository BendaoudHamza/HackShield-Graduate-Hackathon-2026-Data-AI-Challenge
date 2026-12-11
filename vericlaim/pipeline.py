"""Build an EvidenceStore from the synthetic claim pack."""

from datetime import date
import json

from .contract import load_contract_evidence
from .decision import decide
from .fraud import assess_fraud
from .image import extract_images
from .image_consistency import assess_image_consistency
from .intake import evidence, extract_estimate, extract_form


def analyze_claim(dataset_dir, claim_id):
    claims = read_rows(dataset_dir / "claims.json", "claim_id")
    policies = read_rows(dataset_dir / "policies.json", "policy_id")
    claim = claims.get(claim_id)
    if claim is None:
        raise ValueError(f"Unknown claim: {claim_id}")

    clauses = load_contract_evidence(dataset_dir / "contracts" / "auto-policy-synthetic.md")
    facts = []
    try:
        facts.extend(extract_form(claim))
        facts.append(extract_estimate(claim["attachments"], dataset_dir))
        facts.append(extract_policy(claim, policies))
        facts.extend(extract_images(claim["attachments"], dataset_dir))
    except (KeyError, TypeError, ValueError):
        facts.append(evidence(
            "ev-input-invalid", "form", f"claims.json#/{claim_id}",
            "Un champ nécessaire de la déclaration ou de la police est invalide.",
            {"status": "invalid_input"},
        ))

    facts.extend(clauses.values())
    score, signals, consistency, rules = assess_consistency(facts)
    store = {
        "claim_id": claim_id,
        "domain": "auto",
        "evidences": facts,
        "fraud": {"score": score, "signals": signals, "rules": rules},
        "consistency": consistency,
        "image_consistency": assess_image_consistency(facts),
    }
    return {"evidence_store": store, "decision": decide(store)}


def read_rows(path, key):
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError(f"{path.name} must contain a list.")
    indexed = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get(key), str) or not row[key]:
            raise ValueError(f"{path.name} contains a record without a valid {key}.")
        if row[key] in indexed:
            raise ValueError(f"{path.name} contains a duplicate {key}: {row[key]}")
        indexed[row[key]] = row
    return indexed


def extract_policy(claim, policies):
    policy_id = claim["policy_id"]
    policy = policies.get(policy_id)
    if policy is None:
        return evidence(
            "ev-policy-missing", "form", f"claims.json#/{claim['claim_id']}/policy_id",
            f"Impossible de retrouver la police {policy_id}.", {"status": "missing"},
        )

    start = date.fromisoformat(policy["effective_from"])
    end = date.fromisoformat(policy["effective_to"])
    incident = date.fromisoformat(claim["incident"]["date"])
    coverage = policy["coverage"]
    deductible = policy["deductible_eur"]
    if (
        end < start
        or not isinstance(coverage, list)
        or any(not isinstance(item, str) for item in coverage)
        or type(deductible) is not int
        or deductible < 0
    ):
        raise ValueError("Invalid policy period, coverage or deductible.")

    return evidence(
        "ev-policy-terms", "contract", f"policies.json#/{policy_id}",
        f"Police du {start} au {end}, garanties {', '.join(coverage)}, franchise de {deductible} EUR.",
        {
            "active_on_incident_date": start <= incident <= end,
            "effective_from": start.isoformat(),
            "effective_to": end.isoformat(),
            "coverage": coverage,
            "deductible_eur": deductible,
        },
    )


def assess_consistency(facts):
    by_id = {fact["evidence_id"]: fact["attributes"] for fact in facts}
    if "ev-input-invalid" in by_id or "ev-policy-missing" in by_id:
        return 0.0, [], {"status": "ambiguous", "issues": ["Données de déclaration ou de police indisponibles."]}, []

    if "ev-estimate-status" in by_id:
        state = by_id["ev-estimate-status"]["status"]
        return 0.0, [], {"status": "ambiguous", "issues": [f"État du devis : {state}."]}, []

    # Explainable rules, see vericlaim/fraud.py. Signals only count for collisions.
    fraud = assess_fraud(facts)
    status = "inconsistent" if fraud["issues"] else "consistent"
    return fraud["score"], fraud["signals"], {"status": status, "issues": fraud["issues"]}, fraud["rules"]
