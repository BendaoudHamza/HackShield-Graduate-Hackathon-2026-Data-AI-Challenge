from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from backend.arbiter import DeterministicBlindArbiter
from backend.coherence import audit_claim_coherence
from backend.evidence.models import (
    AgentResult, ArbiterInput, ConsistencyAssessment, ConsistencyStatus, Decision,
    DecisionResult, DecisionRoute, Evidence, EvidenceStore, FraudAssessment, SourceType,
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


def _attributes(evidences: list[Evidence], evidence_id: str) -> dict:
    item = next((evidence for evidence in evidences if evidence.evidence_id == evidence_id), None)
    return item.attributes if item is not None else {}


def build_claim_from_agent_results(
    claim: dict,
    policy: dict,
    agent_results: list[AgentResult],
) -> tuple[EvidenceStore, DecisionResult]:
    """Build the decision boundary exclusively from specialist evidence."""

    evidences = [evidence for result in agent_results for evidence in result.evidences]
    incident_raw = _attributes(evidences, "ev-form-incident-date").get("incident_date")
    declared_raw = _attributes(evidences, "ev-form-declared-amount").get("amount_eur")
    incident_type = _attributes(evidences, "ev-form-incident-type").get("incident_type", "unknown")
    estimate_date_raw = _attributes(evidences, "ev-pdf-estimate-date").get("estimate_date")
    estimate_amount_raw = _attributes(evidences, "ev-pdf-estimate-amount").get("amount_eur")
    incident_date = date.fromisoformat(incident_raw) if isinstance(incident_raw, str) else None
    declared = Decimal(str(declared_raw)) if isinstance(declared_raw, (int, float)) else None
    estimate_date = date.fromisoformat(estimate_date_raw) if isinstance(estimate_date_raw, str) else None
    estimate_amount = Decimal(str(estimate_amount_raw)) if isinstance(estimate_amount_raw, (int, float)) else None
    has_estimate = estimate_date is not None and estimate_amount is not None
    domain = claim.get("domain", "auto")
    effective_from = date.fromisoformat(policy["effective_from"])
    effective_to = date.fromisoformat(policy["effective_to"])
    in_period = incident_date is not None and effective_from <= incident_date <= effective_to
    excluded = incident_type == "mechanical_failure" or (incident_type == "collision" and "collision_damage" not in policy["coverage"])
    fraud_relevant = not excluded or "collision_damage" in policy["coverage"]
    signals = (
        evaluate_fraud(incident_date, declared, estimate_date, estimate_amount, excluded_peril=excluded)
        if fraud_relevant and incident_date is not None and declared is not None
        else []
    )
    if domain != "auto" or incident_date is None or declared is None:
        clause_queries, decision, route = [], Decision.UNDETERMINED, DecisionRoute.HUMAN_REVIEW
    elif incident_type in {"unknown", "other"}:
        clause_queries, decision, route = ["missing evidence requires human review"], Decision.UNDETERMINED, DecisionRoute.HUMAN_REVIEW
    elif incident_type in {"theft", "glass"}:
        clause_queries, decision, route = ["collision covered between policy effective dates"], Decision.NOT_COVERED, DecisionRoute.AUTOMATIC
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
    for clause in retrieved_clauses:
        attributes = {"clause_id": clause.clause_id, "clause_title": clause.title, "clause_text": clause.text, "source_id": "auto-policy"}
        if clause.clause_id == "C-01":
            attributes.update({"coverage_applicable": in_period and incident_type == "collision" and "collision_damage" in policy["coverage"], "effective_from": effective_from.isoformat(), "effective_to": effective_to.isoformat()})
        if clause.clause_id == "C-05":
            attributes["deductible_eur"] = float(Decimal(str(policy["deductible_eur"])))
        evidences.append(Evidence(evidence_id=f"ev-contract-{clause.clause_id.lower()}", source_type=SourceType.CONTRACT, source_ref=clause.source_ref, claim=clause.text, confidence=1, attributes=attributes))
    score = min(0.95, sum(item.contribution for item in signals)) if signals else 0.1
    if incident_date is not None and declared is not None:
        consistency = audit_claim_coherence(incident_date, declared, estimate_date, estimate_amount)
    else:
        consistency = ConsistencyAssessment(
            status=ConsistencyStatus.AMBIGUOUS,
            issues=["Les informations obligatoires du formulaire sont incomplètes."],
        )
    store = EvidenceStore(
        claim_id=claim["claim_id"],
        evidences=evidences,
        fraud=FraudAssessment(score=score, signals=[item.code for item in signals]),
        consistency=consistency,
    )
    result = DeterministicBlindArbiter().decide_sync(ArbiterInput(evidence_store=store))
    return store, result


def run_synthetic_claim(claim: dict, policy: dict) -> tuple[EvidenceStore, DecisionResult]:
    """Run the real specialists on trusted synthetic files, without canned evidence."""

    from backend.multimodal.agents import DocumentAgent, FormAgent, VisionAgent
    from backend.multimodal.pipeline import build_agent_input

    form = {**claim, "domain": claim.get("domain", "auto")}
    agent_input, routing_errors = build_agent_input(form, DATA / "claims.json")
    if routing_errors:
        raise ValueError("; ".join(str(item.get("message", "pièce invalide")) for item in routing_errors))
    results = [
        FormAgent(form_ref_base="claims.json", form_source_id="claims").report(agent_input).result,
        DocumentAgent().report(agent_input).result,
        VisionAgent().report(agent_input).result,
    ]
    return build_claim_from_agent_results(form, policy, results)


def run_official_cases() -> dict[str, tuple[EvidenceStore, DecisionResult]]:
    claims = json.loads((DATA / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: p for p in json.loads((DATA / "policies.json").read_text(encoding="utf-8"))}
    return {claim["claim_id"]: run_synthetic_claim(claim, policies[claim["policy_id"]]) for claim in claims}
