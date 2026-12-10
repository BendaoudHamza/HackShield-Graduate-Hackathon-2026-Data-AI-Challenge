from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from backend.arbiter import DeterministicBlindArbiter
from backend.coherence import audit_claim_coherence
from backend.evidence.models import (
    ArbiterInput, Decision, DecisionResult, DecisionRoute, Evidence, EvidenceStore,
    FraudAssessment, SourceType,
)
from backend.fraud.rules import evaluate_fraud
from backend.rag.contract import parse_contract, search_clauses


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "synthetic-dataset"


def _resolve_attachment(reference: str) -> Path:
    data_root = (ROOT / "data").resolve()
    candidate = (DATA / reference).resolve()
    if not candidate.is_relative_to(data_root) or not candidate.is_file():
        raise ValueError("attachment reference is outside the trusted synthetic data root")
    return candidate


def _read_estimate(path: Path) -> tuple[Decimal, date]:
    text = path.read_text(encoding="utf-8")
    amount = Decimal(re.search(r"Montant total TTC: (\d+(?:\.\d+)?)", text).group(1))
    estimate_date = date.fromisoformat(re.search(r"Date du devis: (\d{4}-\d{2}-\d{2})", text).group(1))
    return amount, estimate_date


def _retrieve_clauses(queries: list[str]) -> list:
    corpus = parse_contract(DATA / "contracts" / "auto-policy-synthetic.md")
    retrieved = []
    for query in queries:
        matches = search_clauses(query, corpus, limit=1)
        if not matches:
            raise ValueError("no contract clause retrieved for a required business rule")
        if matches[0].clause_id not in {item.clause_id for item in retrieved}:
            retrieved.append(matches[0])
    return retrieved


def run_synthetic_claim(claim: dict, policy: dict) -> tuple[EvidenceStore, DecisionResult]:
    incident_date = date.fromisoformat(claim["incident"]["date"])
    declared = Decimal(str(claim["estimated_amount_eur"]))
    attachment_paths = [_resolve_attachment(str(item)) for item in claim.get("attachments", [])]
    estimate_paths = [item for item in attachment_paths if item.suffix.lower() == ".txt"]
    has_estimate = len(estimate_paths) == 1
    estimate_amount, estimate_date = _read_estimate(estimate_paths[0]) if has_estimate else (None, None)
    evidences = [
        Evidence(evidence_id="ev-form-incident-date", source_type="form", source_ref="claims.json#/incident/date", claim=f"Incident date is {incident_date.isoformat()}.", confidence=1, attributes={"incident_date": incident_date.isoformat(), "source_id": "claims"}),
        Evidence(evidence_id="ev-form-declared-amount", source_type="form", source_ref="claims.json#/estimated_amount_eur", claim=f"Declared amount is {declared:.0f} EUR.", confidence=1, attributes={"amount_eur": float(declared), "source_id": "claims"}),
    ]
    if has_estimate:
        evidences.extend([
            Evidence(evidence_id="ev-pdf-estimate-amount", source_type="pdf", source_ref=f"{estimate_paths[0].name}#Montant total TTC", claim=f"Estimate amount is {estimate_amount:.0f} EUR.", confidence=.99, attributes={"amount_eur": float(estimate_amount), "source_id": "estimate"}),
            Evidence(evidence_id="ev-pdf-estimate-date", source_type="pdf", source_ref="repair-estimate.txt#Date du devis", claim=f"Estimate date is {estimate_date.isoformat()}.", confidence=.99, attributes={"estimate_date": estimate_date.isoformat(), "source_id": "estimate"}),
        ])
    incident_type = claim["incident"]["type"]
    domain = claim.get("domain", "auto")
    effective_from = date.fromisoformat(policy["effective_from"])
    effective_to = date.fromisoformat(policy["effective_to"])
    in_period = effective_from <= incident_date <= effective_to
    excluded = incident_type == "mechanical_failure" or (incident_type == "collision" and "collision_damage" not in policy["coverage"])
    fraud_relevant = not excluded or "collision_damage" in policy["coverage"]
    signals = evaluate_fraud(incident_date, declared, estimate_date, estimate_amount, excluded_peril=excluded) if fraud_relevant else []
    if domain != "auto":
        clause_queries, decision, route = [], Decision.UNDETERMINED, DecisionRoute.HUMAN_REVIEW
    elif incident_type not in {"collision", "mechanical_failure"}:
        clause_queries, decision, route = ["missing evidence requires human review"], Decision.UNDETERMINED, DecisionRoute.HUMAN_REVIEW
    elif not in_period:
        clause_queries, decision, route = ["collision covered between policy effective dates"], Decision.NOT_COVERED, DecisionRoute.AUTOMATIC
    elif excluded and "collision_damage" in policy["coverage"] and any(item.risk_level == "high" for item in signals):
        clause_queries, decision, route = ["mechanical failure excluded", "material contradictions fraud review"], Decision.NOT_COVERED, DecisionRoute.FRAUD_REVIEW
    elif excluded:
        clause_queries, decision, route = ["mechanical failure excluded"], Decision.NOT_COVERED, DecisionRoute.AUTOMATIC
    elif not has_estimate:
        clause_queries, decision, route = ["missing evidence requires human review"], Decision.UNDETERMINED, DecisionRoute.HUMAN_REVIEW
    elif signals:
        clause_queries, decision, route = ["collision damage covered", "material contradictions fraud review"], Decision.UNDETERMINED, DecisionRoute.FRAUD_REVIEW
    else:
        clause_queries, decision, route = ["collision damage covered", "deductible subtracted eligible repair amount"], Decision.COVERED, DecisionRoute.AUTOMATIC
    retrieved_clauses = _retrieve_clauses(clause_queries)
    clause_ids = [item.clause_id for item in retrieved_clauses]
    for clause in retrieved_clauses:
        attributes = {"clause_id": clause.clause_id, "clause_title": clause.title, "clause_text": clause.text, "source_id": "auto-policy"}
        if clause.clause_id == "C-01":
            attributes.update({"coverage_applicable": in_period and incident_type == "collision" and "collision_damage" in policy["coverage"], "effective_from": effective_from.isoformat(), "effective_to": effective_to.isoformat()})
        if clause.clause_id == "C-05":
            attributes["deductible_eur"] = float(Decimal(str(policy["deductible_eur"])))
        evidences.append(Evidence(evidence_id=f"ev-contract-{clause.clause_id.lower()}", source_type=SourceType.CONTRACT, source_ref=clause.source_ref, claim=clause.text, confidence=1, attributes=attributes))
    score = min(0.95, sum(item.contribution for item in signals)) if signals else 0.1
    store = EvidenceStore(
        claim_id=claim["claim_id"],
        evidences=evidences,
        fraud=FraudAssessment(score=score, signals=[item.code for item in signals]),
        consistency=audit_claim_coherence(incident_date, declared, estimate_date, estimate_amount),
    )
    result = DeterministicBlindArbiter().decide_sync(ArbiterInput(evidence_store=store))
    return store, result


def run_official_cases() -> dict[str, tuple[EvidenceStore, DecisionResult]]:
    claims = json.loads((DATA / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((DATA / "policies.json").read_text(encoding="utf-8"))}
    return {claim["claim_id"]: run_synthetic_claim(claim, policies[claim["policy_id"]]) for claim in claims}
