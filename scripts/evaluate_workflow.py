"""Local verification harness. Test-only bridge for the unimplemented extraction stage."""

from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sys
from time import perf_counter

import httpx
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DEMO = DATA / "sample-claim"
DATASET = DATA / "synthetic-dataset"
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings, get_settings
from app.ingestion.loader import load_claim, load_claims
from app.ingestion.pipeline import ingest_claim
from app.main import app
from app.schemas.arbitration import ArbitrationEvidenceStore
from app.schemas.claim_evidence import ClaimEvidenceInput
from app.schemas.consistency_audit import ConsistencyAuditResult
from app.schemas.contract_reasoning import ContractReasoningResult
from app.schemas.fraud_analysis import FraudAnalysisResult

VISION_FIXTURES = {
    item["source_ref"].partition("#")[0]: item
    for item in json.loads((DEMO / "expected-evidence-store.json").read_text(encoding="utf-8"))["evidences"]
    if item["source_type"] == "image"
}
ZONE = {"damage-left-side.svg": "left", "damage-front-bumper.svg": "front", "damage-rear-view.svg": "rear"}
AUDIT = ["consistent", "ambiguous", "inconsistent", "consistent"]
LETTER = {"covered": "coverage_proposal", "not_covered": "decline_proposal", "undetermined": "review_notice"}


def bridge(ingested, reference):
    claim = ingested.claim
    incident = claim.incident
    fields = {
        "policy_id": claim.policy_id, "incident_date": incident.date.isoformat(),
        "incident_description": incident.description, "estimated_amount_eur": claim.estimated_amount_eur,
    }
    if incident.type:
        fields["incident_type"] = incident.type
    if "without a collision" in incident.description.casefold():
        fields["collision_reported"] = False
    if "lateral" in incident.description.casefold():
        fields["damage_side"] = "lateral"
    rows = [{
        "evidence_id": "ev-form-declared-incident", "source_type": "form", "claim": incident.description,
        "source_ref": reference, "confidence": 1, "attributes": fields,
    }]
    for attachment in ingested.attachments:
        source = attachment.resolved_path
        if attachment.classification.file_format == "txt":
            text = source.read_text(encoding="utf-8")
            amount = re.search(r"^Montant total TTC:\s*(\d+) EUR$", text, re.M)
            date = re.search(r"^Date du devis:\s*(\d{4}-\d{2}-\d{2})$", text, re.M)
            assert amount and date, source.name
            rows.append({
                "evidence_id": "ev-pdf-estimate", "source_type": "pdf", "source_ref": attachment.source_ref,
                "claim": text.strip(), "confidence": 1,
                "attributes": {"amount_eur": int(amount.group(1)), "estimate_date": date.group(1)},
            })
        elif source.name in VISION_FIXTURES:
            item = deepcopy(VISION_FIXTURES[source.name])
            item["attributes"]["damage_side"] = ZONE[source.name]
            rows.append(item)
    return {"claim_id": claim.claim_id, "domain": claim.domain, "evidences": rows}


def post(client, step, body):
    response = client.post("/claims/" + step, json=body)
    response.raise_for_status()
    return response.json()


def run(client, raw_claim, source_dir, reference, expected, audit_expected, perturbation=None):
    start = perf_counter()
    ingestion = ingest_claim(raw_claim, source_dir, DATA)
    ingested = {
        "status": ingestion.status,
        "attachments": [
            {"reference": item.source_ref, "format": item.classification.file_format}
            for item in ingestion.attachments
        ],
        "errors": [item.code for item in ingestion.errors],
    }
    if perturbation == "invalid_json_fields":
        passed = ingestion.status == "failed" and ingestion.claim is None
        print(raw_claim["claim_id"], perturbation, ingestion.status, "PASS" if passed else "FAIL", flush=True)
        return {"case": raw_claim["claim_id"], "perturbation": perturbation, "ingestion": ingested,
                "checks": {"invalid_claim_rejected_at_ingestion": passed}}
    evidence = bridge(ingestion, reference)
    contract = post(client, "contract-reasoning", evidence)
    fraud = post(client, "fraud-analysis", evidence)
    audit = post(client, "consistency-audit", {
        "evidence_store": evidence, "contract_reasoning": contract, "fraud_analysis": fraud,
    })
    store = ArbitrationEvidenceStore.from_steps(
        ClaimEvidenceInput.model_validate(evidence), ContractReasoningResult.model_validate(contract),
        FraudAnalysisResult.model_validate(fraud), ConsistencyAuditResult.model_validate(audit),
    )
    decision = post(client, "arbitration", store.model_dump(mode="json"))
    letter = post(client, "output-letter", decision)
    ids = {item["evidence_id"] for item in evidence["evidences"]}
    clause_ids = {citation["clause_id"] for citation in contract["citations"]
                  if citation["evidence_ids"] and set(citation["evidence_ids"]) <= ids}
    contract_text = (DATASET / "contracts" / "auto-policy-synthetic.md").read_text(encoding="utf-8")
    clause_ids &= set(re.findall(r"^## Clause (C-\d+)", contract_text, re.M))
    anticipated_amount = Decimal("1550") if expected["coverage_decision"] == "covered" else None
    amount = decision["eligible_amount_eur"]
    checks = {
        "ingestion": ingestion.status == ("partial" if perturbation == "missing_estimate" else "success"),
        "attachment_errors": ingested["errors"] == (
            ["attachment_not_found"] if perturbation == "missing_estimate" else []
        ),
        "contract": contract["coverage_decision"] == expected["coverage_decision"],
        "fraud_risk": fraud["risk_level"] == expected["fraud_risk"],
        "audit": audit["consistency"]["status"] == audit_expected,
        "decision": decision["decision"] == expected["coverage_decision"],
        "route": decision["route"] == expected["route"],
        "amount": (Decimal(amount) if amount is not None else None) == anticipated_amount,
        "required_citations": set(expected["required_citations"]).issubset(decision["citations"]),
        "valid_citations": set(decision["citations"]).issubset(ids | clause_ids),
        "supported_conclusion": bool(decision["citations"]) or (
            decision["decision"] == "undetermined" and decision["needs_human_review"]
        ),
        "draft_letter": letter["status"] == "draft" and letter["letter_type"] == LETTER[expected["coverage_decision"]],
    }
    if raw_claim["claim_id"] == "CLM-DEMO-001":
        checks["policy_missing_reported"] = contract["reason"] == "policy_unavailable"
    passed = all(checks.values())
    print(raw_claim["claim_id"], perturbation or "reference", ingestion.status, contract["reason"],
          audit["consistency"]["status"], decision["route"], decision["llm_status"],
          "PASS" if passed else "FAIL: " + ", ".join(key for key, value in checks.items() if not value),
          flush=True)
    return {
        "case": raw_claim["claim_id"], "perturbation": perturbation,
        "elapsed_seconds": round(perf_counter() - start, 3), "checks": checks, "ingestion": ingested,
        "evidence": evidence, "arbitration_input": store.model_dump(mode="json"),
        "contract": contract, "fraud": fraud, "audit": audit,
        "decision": decision, "letter": letter,
    }


def main():
    labels = json.loads((DATASET / "expected-results.json").read_text(encoding="utf-8"))
    claims = load_claims(DATASET / "claims.json")
    demo = load_claim(DEMO / "claim.json")
    current = get_settings().model_copy(update={"data_dir": DATA})
    docker = "--docker" in sys.argv[1:]
    case_numbers = [int(arg.split("=", 1)[1]) for arg in sys.argv[1:] if arg.startswith("--case=")]
    if docker:
        modes = {"docker": current}
    else:
        modes = {"local": Settings(data_dir=DATA, groq_api_key="")}
        if "--llm" in sys.argv and current.groq_api_key.get_secret_value().strip():
            modes["llm"] = current
    results = {}
    infrastructure = {}
    for mode, configuration in modes.items():
        print("Mode:", mode, flush=True)
        app.dependency_overrides[get_settings] = lambda: configuration
        connection = httpx.Client(base_url="http://localhost:8000", timeout=30) if docker else TestClient(app)
        with connection as client:
            if docker:
                for name, url in {
                    "backend": "/health", "backend_to_vision": "/health/vision",
                    "vision": "http://localhost:8001/health",
                    "web_client": f"http://localhost:{os.getenv('WEB_PORT', '3000')}/",
                    "web_agent": f"http://localhost:{os.getenv('WEB_PORT', '3000')}/agent",
                }.items():
                    response = client.get(url)
                    response.raise_for_status()
                    infrastructure[name] = response.status_code if name.startswith("web_") else response.json()
                assert infrastructure["backend_to_vision"]["status"] == "healthy"
            cases = [
                run(client, raw, DATASET, f"claims.json#/{number - 1}/incident", expected, audit)
                for number, (raw, expected, audit) in enumerate(zip(claims, labels, AUDIT, strict=True), 1)
                if not case_numbers or number in case_numbers
            ]
            if mode == "local":
                demo_expected = dict(coverage_decision="undetermined", route="human_review",
                                     fraud_risk="unknown", required_citations=[])
                cases.append(run(client, demo, DEMO, "claim.json#/incident", demo_expected, "ambiguous"))
                missing = deepcopy(claims[0])
                missing["attachments"][-1] = "../sample-claim/nonexistent-estimate.txt"
                cases.append(run(client, missing, DATASET, "claims.json#/0/incident", labels[1], "ambiguous", "missing_estimate"))
                malformed = deepcopy(claims[0])
                malformed["incident"]["date"] = "not-a-date"
                cases.append(run(client, malformed, DATASET, "claims.json", {}, "", "invalid_json_fields"))
        results[mode] = cases
    app.dependency_overrides.pop(get_settings, None)
    suffix = "-cases-" + "-".join(map(str, case_numbers)) if case_numbers else ""
    filename = f"global-workflow{'-docker' if docker else ''}-validation{suffix}.json"
    destination = ROOT / "results" / filename
    destination.write_text(json.dumps({
        "tested_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Real ingestion, test-only bridge from prepared attachments to evidence, actual member 2 routes.",
        "infrastructure": infrastructure,
        "results": results,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    failed = [(mode, row["case"]) for mode, rows in results.items() for row in rows if not all(row["checks"].values())]
    print("Report:", destination)
    if failed:
        raise SystemExit(f"Failed cases: {failed}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
