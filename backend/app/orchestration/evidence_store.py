"""Validate the public EvidenceStore and the structured handoff to arbitration."""

import json
from functools import lru_cache
from math import isfinite
from pathlib import Path

from jsonschema.exceptions import SchemaError, ValidationError as SchemaValidationError
from jsonschema.validators import validator_for

from app.schemas.arbitration import ArbitrationEvidenceStore, ArbitrationResult
from app.schemas.claim_processing import EvidenceStoreFraud, EvidenceStoreResponse
from app.schemas.consistency_audit import Consistency
from app.schemas.evidence import Evidence
from app.services.contract_retrieval import ContractIndex

CONTRACT_FILENAME = "auto-policy-synthetic.md"


class EvidenceStoreInvalid(ValueError):
    pass


class CitationInvalid(ValueError):
    pass


@lru_cache(maxsize=8)
def _validator(path: Path):
    schema = json.loads(path.read_text(encoding="utf-8"))
    validator_class = validator_for(schema, default=None)
    if validator_class is None:
        raise ValueError("Unrecognized EvidenceStore schema draft")
    validator_class.check_schema(schema)
    return validator_class(schema)


def validate_store(
    store: ArbitrationEvidenceStore, schema_path: Path, index: ContractIndex,
) -> EvidenceStoreResponse:
    ids = [item.evidence_id for item in store.evidences]
    if len(ids) != len(set(ids)):
        raise EvidenceStoreInvalid("Evidence identifiers must be unique within a claim")
    if not any(item.confidence > 0 and item.source_type != "contract" for item in store.evidences):
        raise EvidenceStoreInvalid("Claim has no usable extracted evidence")
    score, risk = store.fraud.score, store.fraud.risk_level
    if (score is None) != (risk == "unknown") or (score is not None and not isfinite(score)):
        raise EvidenceStoreInvalid("Fraud score and risk level are inconsistent")

    evidence_ids = {item.evidence_id for item in store.evidences if item.confidence > 0}
    contract = store.contract_reasoning
    if contract.reason == "citation_invalid" or (contract.coverage_decision != "undetermined" and not contract.citations):
        raise CitationInvalid("Contract conclusion lacks valid citations")
    clause_ids = set()
    for citation in contract.citations:
        clause = index.clauses.get(citation.clause_id)
        if (
            clause is None or clause.clause_id in clause_ids
            or clause.text != citation.quote
            or citation.source_ref != f"{CONTRACT_FILENAME}#{clause.clause_id}"
            or not citation.evidence_ids or len(citation.evidence_ids) != len(set(citation.evidence_ids))
            or not set(citation.evidence_ids) <= evidence_ids
        ):
            raise CitationInvalid("Contract citation cannot be resolved")
        clause_ids.add(clause.clause_id)
    for signal in store.fraud.signal_details:
        if not signal.evidence_ids or not set(signal.evidence_ids) <= evidence_ids:
            raise CitationInvalid("Fraud signal cannot be traced to evidence")
    for issue in store.consistency.issue_details:
        if issue.code == "citation_invalid" or not set(issue.evidence_ids) <= evidence_ids:
            raise CitationInvalid("Audit issue contains invalid evidence references")

    try:
        public = EvidenceStoreResponse(
            claim_id=store.claim_id, domain=store.domain,
            evidences=[Evidence.model_validate(item.model_dump(exclude_none=True)) for item in store.evidences],
            fraud=EvidenceStoreFraud(score=score, signals=store.fraud.signals),
            consistency=Consistency(status=store.consistency.status, issues=store.consistency.issues),
        )
        _validator(schema_path).validate(public.model_dump(mode="json"))
    except (OSError, ValueError, SchemaError, SchemaValidationError) as exc:
        raise EvidenceStoreInvalid("EvidenceStore does not satisfy the official contract") from exc
    return public


def validate_decision(
    result: ArbitrationResult, store: ArbitrationEvidenceStore,
) -> ArbitrationResult:
    decision = ArbitrationResult.model_validate(result.model_dump())
    evidence_ids = {item.evidence_id for item in store.evidences if item.confidence > 0}
    clause_ids = {item.clause_id for item in store.contract_reasoning.citations}
    links = set(decision.citations)
    if len(links) != len(decision.citations) or not links <= (evidence_ids | clause_ids):
        raise CitationInvalid("Decision refers to unavailable evidence or clauses")
    if (
        decision.claim_id != store.claim_id
        or decision.fraud_score != store.fraud.score
        or decision.needs_human_review != (decision.route != "automatic")
        or not decision.explanation.strip()
    ):
        raise ValueError("Decision does not match the validated store")
    if decision.route == "automatic":
        contract = store.contract_reasoning
        if not clause_ids or not clause_ids <= links or not links.intersection(evidence_ids):
            raise CitationInvalid("Automatic decision lacks required citations")
        cited_evidence = {ref for cite in contract.citations for ref in cite.evidence_ids}
        if not cited_evidence <= links:
            raise CitationInvalid("Automatic decision omits supporting evidence")
        if (
            decision.decision == "undetermined" or decision.decision != contract.coverage_decision
            or decision.eligible_amount_eur != contract.eligible_amount_eur
            or store.consistency.requires_review or store.consistency.status != "consistent"
            or store.fraud.risk_level != "low"
            or (decision.decision == "covered" and (
                decision.eligible_amount_eur is None or decision.eligible_amount_eur < 0
            ))
            or (decision.decision == "not_covered" and decision.eligible_amount_eur is not None)
        ):
            raise ValueError("Automatic decision is not supported by the validated store")
    elif decision.decision != "undetermined" or decision.eligible_amount_eur is not None:
        raise ValueError("Review route cannot conclude coverage or grant an amount")
    return decision
