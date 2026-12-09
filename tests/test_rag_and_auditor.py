"""Tests for Hybrid Contract RAG, Consistency Auditor, and Explainable Fraud Scorer."""

from vericlaim.auditor import ConsistencyAuditor
from vericlaim.config import get_settings
from vericlaim.fraud import FraudScorer
from vericlaim.rag import HybridContractRAG
from vericlaim.schemas import ConsistencyStatus, EvidenceItem, FraudRiskLevel, SourceType


def test_hybrid_rag_retrieves_expected_clauses() -> None:
    settings = get_settings()
    rag = HybridContractRAG(settings.default_contract_path)
    assert rag.clause_ids() == {"C-01", "C-02", "C-03", "C-04", "C-05"}

    mech = rag.retrieve("mechanical failure engine breakdown exclusion", top_k=2)
    assert mech[0].clause_id == "C-02"

    ded = rag.retrieve("deductible subtracted eligible amount", top_k=2)
    assert any(c.clause_id == "C-05" for c in ded)


def test_auditor_and_fraud_scorer_detect_syn003_contradictions() -> None:
    evidences = [
        EvidenceItem(
            evidence_id="ev-form-incident-date",
            source_type=SourceType.FORM,
            claim="Date: 2026-11-25",
            confidence=1.0,
            attributes={"incident_date": "2026-11-25"},
        ),
        EvidenceItem(
            evidence_id="ev-form-incident-type",
            source_type=SourceType.FORM,
            claim="Type collision, Major damage reported after an alleged overnight incident.",
            confidence=1.0,
            attributes={
                "incident_type": "collision",
                "description": "Major damage reported after an alleged overnight incident.",
            },
        ),
        EvidenceItem(
            evidence_id="ev-form-declared-amount",
            source_type=SourceType.FORM,
            claim="9800 EUR",
            confidence=1.0,
            attributes={"declared_amount_eur": 9800.0},
        ),
        EvidenceItem(
            evidence_id="ev-policy-coverage",
            source_type=SourceType.CONTRACT,
            claim="Collision covered",
            confidence=1.0,
            attributes={"coverage": ["collision_damage"], "deductible_eur": 750.0},
        ),
        EvidenceItem(
            evidence_id="ev-policy-effective-dates",
            source_type=SourceType.CONTRACT,
            claim="Valid",
            confidence=1.0,
            attributes={"policy_active_on_incident_date": True},
        ),
        EvidenceItem(
            evidence_id="ev-pdf-estimate-amount",
            source_type=SourceType.PDF,
            claim="1850 EUR",
            confidence=0.98,
            attributes={"amount_eur": 1850.0, "estimate_date": "2026-11-18"},
        ),
        EvidenceItem(
            evidence_id="ev-pdf-estimate-date",
            source_type=SourceType.PDF,
            claim="2026-11-18",
            confidence=0.98,
            attributes={"estimate_date": "2026-11-18"},
        ),
        EvidenceItem(
            evidence_id="ev-image-damage-left-side",
            source_type=SourceType.IMAGE,
            claim="Dommage modere portiere avant gauche",
            confidence=0.9,
            attributes={
                "zone": "portiere avant gauche",
                "severity": "moderate",
                "damage_detected": True,
            },
        ),
    ]

    auditor = ConsistencyAuditor()
    ctx = auditor.audit(evidences)
    assert ctx.assessment.status == ConsistencyStatus.INCONSISTENT
    assert ctx.estimate_predates_incident is True
    assert ctx.amount_mismatch_ratio > 4.0

    fraud_assessment, risk = FraudScorer().score(ctx)
    assert risk == FraudRiskLevel.HIGH
    assert fraud_assessment.score >= 0.55
    assert any("ne constitue pas une preuve" in s for s in fraud_assessment.signals)


def test_exclusion_gate_keeps_mechanical_failure_low_risk() -> None:
    evidences = [
        EvidenceItem(
            evidence_id="ev-form-incident-type",
            source_type=SourceType.FORM,
            claim="mechanical_failure",
            confidence=1.0,
            attributes={"incident_type": "mechanical_failure"},
        ),
        EvidenceItem(
            evidence_id="ev-policy-coverage",
            source_type=SourceType.CONTRACT,
            claim="third_party_liability only",
            confidence=1.0,
            attributes={"coverage": ["third_party_liability"], "deductible_eur": 0.0},
        ),
        EvidenceItem(
            evidence_id="ev-pdf-estimate-amount",
            source_type=SourceType.PDF,
            claim="1850 EUR",
            confidence=0.98,
            attributes={"amount_eur": 1850.0, "estimate_date": "2026-11-18"},
        ),
    ]
    ctx = ConsistencyAuditor().audit(evidences)
    assert ctx.excluded_by_policy is True
    _, risk = FraudScorer().score(ctx)
    assert risk == FraudRiskLevel.LOW
