import json

import pytest
from claimshield import provider
from claimshield.fraud import semantic
from claimshield.fraud.rules import Settings, finding, score, structured
from claimshield.models import EvidenceStore
from pydantic import ValidationError


def snapshot(rows, claim_id="FRAUD-TEST"):
    return EvidenceStore.model_validate(
        {
            "claim_id": claim_id,
            "domain": "auto",
            "fraud": {"score": 0, "signals": []},
            "consistency": {"status": "consistent", "issues": []},
            "evidences": [
                {
                    "evidence_id": f"ev-{i}",
                    "source_type": source,
                    "source_ref": f"{source}-{i}.mock",
                    "claim": f"{field}: {value}"[:1400],
                    "confidence": 1,
                    "attributes": {"field": field, "value": value, "extraction_method": "mock"},
                }
                for i, (source, field, value) in enumerate(rows)
            ],
        }
    )


@pytest.mark.parametrize(
    "rows,kind",
    [
        (
            [("form", "estimated_amount_eur", "8 000,00 EUR"), ("pdf", "repair_amount_eur", "€1,850.00")],
            "amount_mismatch",
        ),
        (
            [("form", "incident_date", "03/04/2026"), ("pdf", "incident_date", "2026-04-04")],
            "date_mismatch",
        ),
        ([("form", "incident_date", "03/04/2026"), ("pdf", "estimate_date", "2026-04-04")], None),
        (
            [("form", "incident_date", "03/04/2026"), ("pdf", "estimate_date", "2026-04-02")],
            "record_precedes_incident",
        ),
        ([("pdf", "vehicle_registration", "TEST 123"), ("form", "vehicle_registration", "test-123")], None),
        (
            [("pdf", "vehicle_vin", "1TEST234567890123"), ("form", "vehicle_vin", "2TEST234567890123")],
            "vehicle_identity",
        ),
        (
            [
                ("image", "vehicle_damage", {"vehicle_part": "left_door"}),
                ("form", "vehicle_part", "portière droite"),
            ],
            "damage_location",
        ),
        ([("image", "vehicle_part", "left door"), ("form", "vehicle_part", "portière gauche")], None),
        ([("form", "estimated_amount_eur", 8000)], None),
    ],
)
def test_structured_comparisons(rows, kind):
    store = snapshot(rows)
    n, signals = structured(store, Settings())
    assert [s.type for s in signals] == ([kind] if kind else [])
    risk, band, _ = score(signals, n, Settings())
    if len(rows) == 1:
        assert risk is None and band == "unassessed"
    elif not kind:
        assert risk == 0


def test_correlated_weights_and_invalid_citations():
    store = snapshot(
        [
            ("pdf", "repair_amount_eur", 500),
            ("form", "estimated_amount_eur", 6000),
            ("pdf", "repair_amount_eur", 550),
        ]
    )
    cfg = Settings()
    checks, findings = structured(store, cfg)
    risk, band, details = score(findings, checks, cfg)
    assert risk == 0.55 and band == "elevated" and len(details) == 2
    assert sum(s.score_contribution for s in details) == risk
    with pytest.raises(ValueError, match="citation_invalid"):
        finding(store, "vehicle_identity", ["ev-absent"], "Conflict")
    with pytest.raises(ValidationError):
        Settings(high=0.3, elevated=0.4)


@pytest.mark.parametrize(
    "result,status,count",
    [
        ("valid", "complete", 1),
        ("fabricated", "invalid_output", 0),
        ("wrong_quote", "invalid_output", 0),
        ("malformed", "invalid_output", 0),
        ("error", "provider_error", 0),
        ("omitted", "invalid_output", 0),
    ],
)
def test_verified_semantics(monkeypatch, result, status, count):
    store = snapshot(
        [
            ("form", "incident_description", "Only the rear was damaged."),
            ("image", "vehicle_damage", "Only the front was damaged."),
        ]
    )
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test")
    monkeypatch.setenv("GEMINI_MODEL", "mock")

    class Chain:
        def invoke(self, messages):
            data = json.loads(messages[-1].content)[0]
            if result == "error":
                raise TimeoutError()
            if result == "malformed":
                return {"invalid": True}
            return {
                "comparisons": []
                if result == "omitted"
                else [
                    {
                        "left_id": data["left_id"],
                        "right_id": "ev-foreign" if result == "fabricated" else data["right_id"],
                        "left_quote": "fiction" if result == "wrong_quote" else data["left"],
                        "right_quote": data["right"],
                        "verdict": "contradiction",
                    }
                ]
            }

    monkeypatch.setattr(provider, "structured_workflow", lambda _: Chain())
    checks, signals, actual, calls = semantic.compare(store)
    assert actual == status and len(signals) == count and checks == count and calls == 1


def test_missing_identifier_is_not_a_conflict():
    store = snapshot(
        [("pdf", "vehicle_registration", "non renseigné"), ("form", "vehicle_registration", "TEST123")]
    )
    checks, signals = structured(store, Settings())
    assert checks == 0 and signals == []
