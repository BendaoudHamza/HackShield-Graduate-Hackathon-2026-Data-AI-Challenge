"""Tests for Hybrid Contract RAG and Explainable Fraud Aggregator."""

from __future__ import annotations

from vericlaim.config import Settings
from vericlaim.fraud.fraud_aggregator import evaluate_fraud
from vericlaim.rag.contract_rag import ContractRAG
from vericlaim.schemas import EvidenceItem, EvidenceStore


def test_rag_retrieves_exclusion_for_mechanical_failure() -> None:
    settings = Settings.from_env()
    rag = ContractRAG(settings.default_contract_path)
    store = EvidenceStore(
        claim_id="CLM-TEST-MECH",
        evidences=[
            EvidenceItem(
                evidence_id="ev-form-incident-type",
                source_type="form",
                claim="Declared incident type is 'mechanical_failure' with description: Engine failure.",
                confidence=0.98,
                attributes={"incident_type": "mechanical_failure"},
            )
        ],
    )
    matches = rag.retrieve(store, top_k=3)
    assert matches[0].clause_id == "C-02"


def test_missing_estimate_does_not_accuse_fraud() -> None:
    settings = Settings.from_env()
    store = EvidenceStore(
        claim_id="CLM-TEST-C03",
        evidences=[
            EvidenceItem(
                evidence_id="ev-form-incident-date",
                source_type="form",
                claim="Declared incident date is 2026-11-20.",
                confidence=1.0,
                attributes={"incident_date": "2026-11-20"},
            ),
            EvidenceItem(
                evidence_id="ev-form-incident-type",
                source_type="form",
                claim="Declared incident type is 'collision'.",
                confidence=0.98,
                attributes={"incident_type": "collision", "description": "Front impact"},
            ),
        ],
    )
    assessment = evaluate_fraud(store, settings.fraud_model_path)
    assert assessment.risk_level == "unknown"
    assert "C-03" in assessment.summary.signals[0]
