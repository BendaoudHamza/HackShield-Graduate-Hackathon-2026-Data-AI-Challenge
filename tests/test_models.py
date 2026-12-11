"""Z1 — shared models and EvidenceStore schema validation."""

import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from vericlaim.models import (
    ClaimInput,
    Decision,
    ErrorState,
    Evidence,
    EvidenceStore,
    Policy,
)
from vericlaim.schema import validate_store_json

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample-claim"
SYN = ROOT / "data" / "synthetic-dataset"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _evidence(**overrides) -> dict:
    base = {
        "evidence_id": "ev-form-incident-date",
        "source_type": "form",
        "claim": "Incident date is 2026-11-17.",
        "confidence": 1.0,
    }
    base.update(overrides)
    return base


def _store(evidences: list[dict]) -> dict:
    return {
        "claim_id": "CLM-TEST",
        "domain": "auto",
        "evidences": evidences,
        "fraud": {"score": 0.1, "signals": []},
        "consistency": {"status": "consistent", "issues": []},
    }


# --- EvidenceStore -------------------------------------------------------------------


def test_reference_store_valid_for_pydantic_and_json_schema():
    data = _load(SAMPLE / "expected-evidence-store.json")
    store = EvidenceStore.model_validate(data)
    assert len(store.evidences) == 6
    assert validate_store_json(data) == []


def test_store_dump_roundtrips_through_official_schema():
    store = EvidenceStore.model_validate(_load(SAMPLE / "expected-evidence-store.json"))
    store.error_states.append(ErrorState.LOW_QUALITY)
    assert validate_store_json(store.to_json_dict()) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"evidence_id": "EV_1"},
        {"evidence_id": "ev-Upper"},
        {"confidence": 1.5},
        {"confidence": -0.1},
        {"source_type": "video"},
    ],
)
def test_invalid_evidence_rejected_by_both_validators(bad):
    data = _store([_evidence(**bad)])
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)
    assert validate_store_json(data) != []


def test_duplicate_evidence_ids_rejected():
    data = _store([_evidence(), _evidence(claim="duplicate")])
    with pytest.raises(ValidationError, match="duplicate"):
        EvidenceStore.model_validate(data)


def test_store_lookup_helpers():
    store = EvidenceStore.model_validate(_load(SAMPLE / "expected-evidence-store.json"))
    assert "ev-pdf-estimate-amount" in store.ids()
    assert store.get("ev-pdf-estimate-amount").attributes["amount_eur"] == 1850
    assert store.get("ev-does-not-exist") is None


def test_evidence_model_standalone():
    ev = Evidence(
        **_evidence(source_ref="claim.json#/incident/date", attributes={"incident_date": "2026-11-17"})
    )
    assert ev.source_type == "form"


# --- ClaimInput ----------------------------------------------------------------------


def test_format_a_sample_claim():
    claim = ClaimInput.from_format_a(_load(SAMPLE / "claim.json"), base_dir=SAMPLE)
    assert claim.source_format == "A"
    assert claim.claim_id == "CLM-DEMO-001"
    assert claim.incident.date == date(2026, 11, 17)
    assert claim.declared_amount_eur == 1850
    assert claim.policy is not None and claim.policy.deductible_eur == 300
    assert claim.policy.coverage == ["dommages collision"]
    assert [a.type for a in claim.attachments] == ["image", "image", "image", "pdf"]
    assert claim.attachments[0].resolved(claim.base_dir) == SAMPLE / "damage-left-side.svg"


def test_format_b_synthetic_claims_with_policy_lookup():
    raw_claims = _load(SYN / "claims.json")
    policies = [Policy.model_validate(p) for p in _load(SYN / "policies.json")]
    claims = [ClaimInput.from_format_b(c, policies, base_dir=SYN) for c in raw_claims]

    assert [c.claim_id for c in claims] == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    c1, c2, c3, c4 = claims
    assert c1.source_format == "B"
    assert c1.policy.deductible_eur == 300 and c1.policy.effective_to == date(2026, 12, 31)
    assert [a.type for a in c1.attachments] == ["image", "pdf"]
    assert c1.attachments[0].resolved(c1.base_dir).resolve() == (SAMPLE / "damage-left-side.svg").resolve()
    assert c2.declared_amount_eur == 4200 and len(c2.attachments) == 1
    assert c3.policy.effective_from == date(2026, 6, 1)
    assert c4.incident.type == "mechanical_failure"
    assert c4.policy.coverage == ["third_party_liability"]


def test_format_b_unknown_policy_leaves_policy_empty():
    raw = dict(_load(SYN / "claims.json")[0], policy_id="POL-UNKNOWN")
    claim = ClaimInput.from_format_b(raw, [], base_dir=SYN)
    assert claim.policy is None
    assert claim.policy_id == "POL-UNKNOWN"


# --- Decision ------------------------------------------------------------------------


def _decision(**overrides) -> dict:
    base = {
        "claim_id": "CLM-SYN-001",
        "decision": "covered",
        "route": "automatic",
        "fraud_score": 0.12,
        "fraud_risk": "low",
        "fraud_signals": [],
        "eligible_amount_eur": 1550,
        "citations": ["ev-pdf-estimate-amount", "C-01", "C-05"],
        "confidence": 0.91,
        "needs_human_review": False,
        "explanation": "Collision covered; estimate minus deductible.",
    }
    base.update(overrides)
    return base


def test_valid_automatic_decision():
    d = Decision.model_validate(_decision())
    assert d.evidence_citations() == ["ev-pdf-estimate-amount"]
    assert d.clause_citations() == ["C-01", "C-05"]


@pytest.mark.parametrize("route", ["human_review", "fraud_review"])
def test_review_routes_require_human_review_flag(route):
    with pytest.raises(ValidationError, match="needs_human_review"):
        Decision.model_validate(_decision(route=route, decision="undetermined", needs_human_review=False))


def test_automatic_decision_requires_citations():
    with pytest.raises(ValidationError, match="ev-"):
        Decision.model_validate(_decision(citations=[]))


def test_citation_format_enforced():
    with pytest.raises(ValidationError):
        Decision.model_validate(_decision(citations=["ev-ok", "clause-1"]))


# --- Review fixes --------------------------------------------------------------------


def test_automatic_decision_must_cite_evidence_not_only_clauses():
    with pytest.raises(ValidationError, match="ev-"):
        Decision.model_validate(_decision(citations=["C-01", "C-05"]))


def test_undetermined_cannot_be_automatic():
    with pytest.raises(ValidationError, match="undetermined"):
        Decision.model_validate(_decision(decision="undetermined"))


def test_automatic_route_cannot_flag_human_review():
    with pytest.raises(ValidationError, match="automatic"):
        Decision.model_validate(_decision(needs_human_review=True))


def test_citation_with_trailing_newline_rejected():
    with pytest.raises(ValidationError):
        Decision.model_validate(_decision(citations=["ev-pdf-estimate-amount", "C-01\n"]))


@pytest.mark.parametrize("raw_type", ["document", "photo", "PDF"])
def test_format_a_unknown_attachment_type_does_not_crash(raw_type):
    raw = _load(SAMPLE / "claim.json")
    raw["attachments"] = [{"type": raw_type, "path": "repair-estimate.txt"}]
    claim = ClaimInput.from_format_a(raw, base_dir=SAMPLE)
    assert claim.attachments[0].type == "pdf"  # inferred from the extension
