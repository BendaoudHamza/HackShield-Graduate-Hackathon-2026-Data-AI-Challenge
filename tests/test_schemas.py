"""Tests for vericlaim.schemas (BUILD_GUIDE S2 / S10)."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from vericlaim.schemas import (
    FRAUD_HIGH_THRESHOLD,
    FRAUD_MEDIUM_THRESHOLD,
    Attachment,
    Claim,
    Clause,
    Conclusion,
    Consistency,
    ConsistencyIssue,
    Decision,
    DuplicateEvidenceError,
    ErrorState,
    Evidence,
    EvidenceStore,
    ExtractionError,
    FraudAssessment,
    Incident,
    IntakeError,
    PolicyInfo,
    Signal,
    risk_level_from_score,
)

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = json.loads((ROOT / "contracts" / "evidence-store.schema.json").read_text("utf-8"))
SAMPLE_STORE = ROOT / "data" / "sample-claim" / "expected-evidence-store.json"


def make_evidence(evidence_id: str = "ev-form-incident-date", **overrides) -> Evidence:
    data = {
        "evidence_id": evidence_id,
        "source_type": "form",
        "source_ref": "claim.json#/incident/date",
        "claim": "La date du sinistre declaree est le 2026-11-17.",
        "confidence": 1.0,
        "attributes": {"incident_date": "2026-11-17"},
    }
    data.update(overrides)
    return Evidence(**data)


def make_full_store() -> EvidenceStore:
    store = EvidenceStore(claim_id="CLM-TEST-001")
    store.add(make_evidence())
    store.add(
        make_evidence(
            "ev-pdf-estimate-amount",
            source_type="pdf",
            source_ref="repair-estimate.txt#Montant total TTC",
            claim="Le devis indique 1850 EUR TTC.",
            confidence=0.99,
            attributes={"amount_eur": 1850},
        )
    )
    store.fraud = FraudAssessment(
        score=0.45,
        signals=["amount_mismatch"],
        signal_details=[
            Signal(
                code="amount_mismatch",
                weight=0.35,
                evidence_ids=["ev-pdf-estimate-amount"],
                reason="declared vs estimate",
            ),
            Signal(code="high_amount", weight=0.1, informational=True),
        ],
    )
    store.consistency = Consistency(
        status="inconsistent",
        issues=["amount differs"],
        details=[
            ConsistencyIssue(
                category="contradiction",
                severity="major",
                message="amount differs",
                evidence_ids=["ev-pdf-estimate-amount"],
            )
        ],
    )
    store.add_error(ErrorState.low_quality, "document_agent", "empty text")
    store.clause_ids = ["C-01", "C-05"]
    return store


def validate_against_contract(store: EvidenceStore) -> None:
    jsonschema.validate(json.loads(store.model_dump_json()), CONTRACT_SCHEMA)


# --------------------------------------------------------------------------- #
# Round trip
# --------------------------------------------------------------------------- #


def test_store_json_round_trip_is_lossless() -> None:
    store = make_full_store()
    restored = EvidenceStore.model_validate_json(store.model_dump_json())
    assert restored == store
    assert restored.model_dump_json() == store.model_dump_json()


def test_default_store_round_trips_and_is_fail_safe() -> None:
    store = EvidenceStore(claim_id="CLM-EMPTY")
    assert store.fraud.risk_level == "unknown"
    assert store.consistency.status == "ambiguous"
    assert EvidenceStore.model_validate_json(store.model_dump_json()) == store


def test_decision_round_trip() -> None:
    decision = Decision(
        claim_id="CLM-SYN-001",
        decision="covered",
        route="automatic",
        fraud_score=0.12,
        eligible_amount_eur=1550,
        citations=["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"],
        confidence=0.91,
        needs_human_review=False,
        explanation="ok",
        reasoning=[Conclusion(kind="covered", statement="Collision is covered.", citations=["C-01"])],
        error_states=[ErrorState.needs_human_review],
    )
    assert Decision.model_validate_json(decision.model_dump_json()) == decision
    assert decision.all_citations() == {"ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"}


# --------------------------------------------------------------------------- #
# Evidence validation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "bad_id",
    ["form-incident-date", "EV-form-x", "ev-Form-x", "ev-", "ev-has space", "ev-under_score", "C-01", ""],
)
def test_invalid_evidence_id_rejected(bad_id: str) -> None:
    with pytest.raises(ValidationError):
        make_evidence(bad_id)


@pytest.mark.parametrize("bad_conf", [-0.01, 1.01, 2, float("nan"), float("inf")])
def test_out_of_range_confidence_rejected(bad_conf: float) -> None:
    with pytest.raises(ValidationError):
        make_evidence(confidence=bad_conf)


@pytest.mark.parametrize("ok_conf", [0.0, 0.5, 1.0])
def test_boundary_confidence_accepted(ok_conf: float) -> None:
    assert make_evidence(confidence=ok_conf).confidence == ok_conf


def test_unknown_source_type_rejected() -> None:
    with pytest.raises(ValidationError):
        make_evidence(source_type="video")


@pytest.mark.parametrize(
    "bad_ref",
    [
        "/home/user/claims/claim.json",
        "../sample-claim/damage-left-side.svg",
        "data/sample-claim/claim.json#/incident",
        "C:\\Users\\me\\claim.json",
        "C:/Users/me/claim.json",
        "~/claim.json",
        "file:///tmp/claim.json",
        "line one\nline two",
        "x" * 201,
    ],
)
def test_source_ref_must_be_a_pointer(bad_ref: str) -> None:
    with pytest.raises(ValidationError):
        make_evidence(source_ref=bad_ref)


@pytest.mark.parametrize(
    "ref",
    ["", "claim.json#/incident/date", "repair-estimate.txt#Montant total TTC", "policy-synthetic-001#dommages-collision"],
)
def test_source_ref_pointers_accepted(ref: str) -> None:
    assert make_evidence(source_ref=ref).source_ref == ref


@pytest.mark.parametrize(
    "attributes",
    [{"path": "x.svg"}, {"file_path": "x.svg"}, {"raw_text": "Montant ..."}, {"zone": "/etc/passwd"}, {"zone": "C:\\x"}],
)
def test_attributes_must_not_leak_paths_or_raw_text(attributes: dict) -> None:
    with pytest.raises(ValidationError):
        make_evidence(attributes=attributes)


def test_extra_fields_rejected_and_evidence_is_frozen() -> None:
    with pytest.raises(ValidationError):
        make_evidence(unexpected="x")
    ev = make_evidence()
    with pytest.raises(ValidationError):
        ev.confidence = 0.5  # type: ignore[misc]


# --------------------------------------------------------------------------- #
# EvidenceStore behaviour
# --------------------------------------------------------------------------- #


def test_duplicate_evidence_id_rejected_by_add() -> None:
    store = EvidenceStore(claim_id="CLM-1")
    store.add(make_evidence("ev-form-a"))
    with pytest.raises(DuplicateEvidenceError):
        store.add(make_evidence("ev-form-a", claim="Another sentence."))
    assert len(store.evidences) == 1


def test_duplicate_evidence_id_rejected_on_load() -> None:
    payload = json.loads(make_full_store().model_dump_json())
    payload["evidences"].append(payload["evidences"][0])
    with pytest.raises(ValidationError, match="duplicate evidence_id"):
        EvidenceStore.model_validate(payload)


def test_store_helpers() -> None:
    store = make_full_store()
    assert store.ids() == {"ev-form-incident-date", "ev-pdf-estimate-amount"}
    assert store.get("ev-pdf-estimate-amount") is not None
    assert store.get("ev-made-up") is None
    assert [e.evidence_id for e in store.by_prefix("ev-pdf-")] == ["ev-pdf-estimate-amount"]
    assert store.by_prefix("ev-image-") == []


def test_add_error_accepts_enum_or_string_and_rejects_unknown_state() -> None:
    store = EvidenceStore(claim_id="CLM-1")
    rec = store.add_error("invalid_input", "intake", "bad date")
    assert rec.state is ErrorState.invalid_input
    store.add_error(ErrorState.extraction_failed, "image_agent", "corrupt")
    assert [e.state for e in store.errors] == [ErrorState.invalid_input, ErrorState.extraction_failed]
    with pytest.raises(ValueError):
        store.add_error("boom", "x", "y")


def test_domain_is_auto_by_default_and_restricted() -> None:
    assert EvidenceStore(claim_id="c").domain == "auto"
    with pytest.raises(ValidationError):
        EvidenceStore(claim_id="c", domain="home")


def test_clause_ids_must_look_like_clauses() -> None:
    with pytest.raises(ValidationError):
        EvidenceStore(claim_id="c", clause_ids=["ev-form-a"])


# --------------------------------------------------------------------------- #
# Fraud risk level
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (0.0, "low"),
        (0.12, "low"),
        (0.2999, "low"),
        (FRAUD_MEDIUM_THRESHOLD, "medium"),
        (0.45, "medium"),
        (0.5999, "medium"),
        (FRAUD_HIGH_THRESHOLD, "high"),
        (0.95, "high"),
        (1.0, "high"),
    ],
)
def test_risk_level_thresholds(score: float, expected: str) -> None:
    assert risk_level_from_score(score) == expected
    assert FraudAssessment(score=score).risk_level == expected


def test_risk_level_unknown_when_evidence_insufficient() -> None:
    fraud = FraudAssessment(score=0.9, evidence_insufficient=True)
    assert fraud.risk_level == "unknown"
    assert FraudAssessment.model_validate_json(fraud.model_dump_json()) == fraud


def test_risk_level_follows_score_changes() -> None:
    fraud = FraudAssessment(score=0.1)
    fraud.score = 0.7
    assert fraud.risk_level == "high"


def test_serialized_risk_level_is_checked_against_score() -> None:
    with pytest.raises(ValidationError, match="contradicts score"):
        FraudAssessment.model_validate({"score": 0.1, "signals": [], "risk_level": "high"})
    assert FraudAssessment.model_validate({"score": 0.1, "signals": [], "risk_level": "low"}).risk_level == "low"
    assert FraudAssessment.model_validate({"score": 0.1, "risk_level": "unknown"}).risk_level == "unknown"


def test_fraud_score_and_signal_weight_range() -> None:
    with pytest.raises(ValidationError):
        FraudAssessment(score=1.2)
    with pytest.raises(ValidationError):
        Signal(code="x", weight=-0.1)
    with pytest.raises(ValidationError):
        Signal(code="x", weight=0.1, evidence_ids=["C-01"])


def test_consistent_status_cannot_have_issues() -> None:
    with pytest.raises(ValidationError):
        Consistency(status="consistent", issues=["something"])
    with pytest.raises(ValidationError):
        Consistency(status="great", issues=[])  # type: ignore[arg-type]
    assert Consistency(status="consistent").issues == []


# --------------------------------------------------------------------------- #
# Organizer JSON schema compatibility
# --------------------------------------------------------------------------- #


def test_full_store_validates_against_organizer_schema() -> None:
    validate_against_contract(make_full_store())


def test_default_store_validates_against_organizer_schema() -> None:
    validate_against_contract(EvidenceStore(claim_id="CLM-EMPTY"))


@pytest.mark.skipif(not SAMPLE_STORE.exists(), reason="organizer sample data not present")
def test_organizer_sample_store_loads_and_round_trips() -> None:
    raw = json.loads(SAMPLE_STORE.read_text("utf-8"))
    jsonschema.validate(raw, CONTRACT_SCHEMA)
    store = EvidenceStore.model_validate(raw)
    assert store.claim_id == "CLM-DEMO-001"
    assert len(store.evidences) == 6
    assert store.fraud.risk_level == "low"
    assert EvidenceStore.model_validate_json(store.model_dump_json()) == store
    validate_against_contract(store)
    # The code's output still carries every field the organizer file has.
    dumped = json.loads(store.model_dump_json())
    assert dumped["evidences"] == raw["evidences"]
    assert dumped["fraud"]["score"] == raw["fraud"]["score"]
    assert dumped["fraud"]["signals"] == raw["fraud"]["signals"]


def test_organizer_schema_rejects_what_our_models_reject() -> None:
    """Sanity check on the test itself: the contract schema is not vacuous."""
    payload = json.loads(make_full_store().model_dump_json())
    payload["evidences"][0]["confidence"] = 1.5
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(payload, CONTRACT_SCHEMA)


def test_model_json_schema_exposes_required_contract_fields() -> None:
    schema = EvidenceStore.model_json_schema()
    assert {"claim_id"} <= set(schema["required"])
    assert {"claim_id", "domain", "evidences", "fraud", "consistency"} <= set(schema["properties"])


# --------------------------------------------------------------------------- #
# Clause, Decision, Claim, exceptions
# --------------------------------------------------------------------------- #


def test_clause_id_pattern() -> None:
    assert Clause(clause_id="C-01", title="Collision", text="...").clause_id == "C-01"
    for bad in ("c-01", "C-1", "C01", "ev-form-a"):
        with pytest.raises(ValidationError):
            Clause(clause_id=bad, title="t", text="x")


def _decision_kwargs(**overrides):
    base = {
        "claim_id": "CLM-1",
        "decision": "undetermined",
        "route": "human_review",
        "confidence": 0.5,
        "needs_human_review": True,
        "explanation": "x",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "overrides",
    [
        {"decision": "approved"},
        {"route": "auto"},
        {"confidence": 1.1},
        {"fraud_score": -0.1},
        {"eligible_amount_eur": -5},
        {"error_states": ["not_a_state"]},
    ],
)
def test_decision_rejects_invalid_values(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        Decision(**_decision_kwargs(**overrides))


def test_decision_keeps_unknown_citation_ids_for_the_validator_to_judge() -> None:
    decision = Decision(**_decision_kwargs(citations=["ev-made-up"]))
    assert decision.citations == ["ev-made-up"]


def test_claim_normalized_models() -> None:
    claim = Claim(
        claim_id="CLM-1",
        policy_id="POL-1",
        incident=Incident(date="2026-11-17", type="collision", description="d"),
        declared_amount_eur=1850,
        attachments=[
            Attachment(type="image", path="../sample-claim/damage-left-side.svg", exists=True),
            Attachment(type="document", path="repair-estimate.txt", exists=False),
        ],
        policy=PolicyInfo(
            policy_id="POL-1",
            effective_from="2026-01-01",
            effective_to="2026-12-31",
            coverage=["collision_damage"],
            deductible_eur=300,
        ),
    )
    assert claim.incident.date.isoformat() == "2026-11-17"
    assert claim.attachments[0].name == "damage-left-side.svg"
    assert Claim.model_validate_json(claim.model_dump_json()) == claim


@pytest.mark.parametrize(
    "overrides",
    [
        {"declared_amount_eur": 0},
        {"declared_amount_eur": -10},
        {"incident": {"date": "17/11/2026"}},
        {"incident": {"date": "2026-11-17", "type": "theft"}},
        {"policy": {"policy_id": "OTHER"}},
        {"policy": {"policy_id": "POL-1", "effective_from": "2026-12-31", "effective_to": "2026-01-01"}},
    ],
)
def test_claim_rejects_invalid_values(overrides: dict) -> None:
    data = {
        "claim_id": "CLM-1",
        "policy_id": "POL-1",
        "incident": {"date": "2026-11-17"},
        "declared_amount_eur": 100,
    }
    data.update(overrides)
    with pytest.raises(ValidationError):
        Claim.model_validate(data)


def test_attachment_type_is_restricted() -> None:
    with pytest.raises(ValidationError):
        Attachment(type="exe", path="x.exe", exists=True)  # type: ignore[arg-type]


def test_exceptions() -> None:
    err = IntakeError(["bad date", "unknown policy"])
    assert err.problems == ["bad date", "unknown policy"]
    assert "bad date" in str(err)
    assert err.state is ErrorState.invalid_input
    assert IntakeError("single").problems == ["single"]

    default = ExtractionError("boom")
    assert default.state is ErrorState.extraction_failed
    low = ExtractionError("garbage", state=ErrorState.low_quality, where="document_agent")
    assert low.state is ErrorState.low_quality
    assert low.where == "document_agent"