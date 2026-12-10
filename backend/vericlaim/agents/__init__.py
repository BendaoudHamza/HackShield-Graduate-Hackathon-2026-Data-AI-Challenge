"""Specialist agents: intake, classifier, extractors, image, fraud, consistency, arbiter, writer."""

from vericlaim.agents.arbiter import (
    ArbiterResult,
    arbitrate,
    rule_based_decision,
    store_fraud_risk,
)
from vericlaim.agents.citations import CitationReport, validate_citations
from vericlaim.agents.classifier import ClassificationResult, classify_attachments, classify_file
from vericlaim.agents.consistency import ConsistencyResult, run_consistency_agent
from vericlaim.agents.contract import (
    analysis_queries,
    claim_queries,
    finding_queries,
    run_contract_agent,
)
from vericlaim.agents.document import DocumentFacts, run_document_agent
from vericlaim.agents.form import normalize_coverage, run_form_agent
from vericlaim.agents.fraud import FraudResult, noisy_or, risk_level, run_fraud_agent
from vericlaim.agents.guardrails import GuardrailResult, apply_guardrails
from vericlaim.agents.image import run_image_agent
from vericlaim.agents.intake import (
    IntakeResult,
    load_sample_claim,
    load_synthetic_case,
    run_intake,
)
from vericlaim.agents.writer import template_letter, write_letter

__all__ = [
    "ArbiterResult",
    "CitationReport",
    "GuardrailResult",
    "apply_guardrails",
    "arbitrate",
    "rule_based_decision",
    "store_fraud_risk",
    "template_letter",
    "validate_citations",
    "write_letter",
    "ClassificationResult",
    "ConsistencyResult",
    "DocumentFacts",
    "FraudResult",
    "IntakeResult",
    "analysis_queries",
    "claim_queries",
    "classify_attachments",
    "classify_file",
    "finding_queries",
    "load_sample_claim",
    "load_synthetic_case",
    "noisy_or",
    "normalize_coverage",
    "risk_level",
    "run_consistency_agent",
    "run_contract_agent",
    "run_document_agent",
    "run_form_agent",
    "run_fraud_agent",
    "run_image_agent",
    "run_intake",
]
