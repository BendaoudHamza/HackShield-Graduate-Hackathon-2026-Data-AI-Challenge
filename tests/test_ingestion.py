import json
from datetime import date
from pathlib import Path

import pytest

from vericlaim.ingestion import (
    build_evidence_store,
    load_policies,
    load_sample_claim,
    load_synthetic_claim,
    load_synthetic_claims,
    parse_repair_estimate,
)
from vericlaim.schemas import EvidenceStore, IngestionError

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = REPO_ROOT / "data" / "sample-claim"
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
SAMPLE_CLAIM = SAMPLE_DIR / "claim.json"
ESTIMATE = SAMPLE_DIR / "repair-estimate.txt"
CLAIMS = SYN_DIR / "claims.json"
POLICIES = SYN_DIR / "policies.json"


# ------------------------------------------------------------------ helpers
def write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def sample_dict() -> dict:
    return json.loads(SAMPLE_CLAIM.read_text(encoding="utf-8"))


def synthetic_claim_dict(**overrides) -> dict:
    base = {
        "claim_id": "CLM-T-1",
        "policy_id": "POL-T-1",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Impact."},
        "estimated_amount_eur": 1000,
        "attachments": [],
        "reported_by": "policyholder",
    }
    base.update(overrides)
    return base


def policy_dict(**overrides) -> dict:
    base = {
        "policy_id": "POL-T-1",
        "product": "p",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "coverage": ["collision_damage"],
        "deductible_eur": 100,
    }
    base.update(overrides)
    return base


def synthetic_files(tmp_path: Path, claims: list, policies: list | None = None):
    ds = tmp_path / "ds"
    return (
        write_json(ds / "claims.json", claims),
        write_json(ds / "policies.json", policies if policies is not None else [policy_dict()]),
    )


def write_estimate(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "estimate.txt"
    path.write_text(text, encoding="utf-8")
    return path


GOOD_ESTIMATE = (
    "Reference: DEV-9\nVehicule: X\nZone: capot\n"
    "Montant total TTC: 100 EUR\nDate du devis: 2026-11-18\n"
)


# ------------------------------------------------------------ sample claim
def test_load_sample_claim_values():
    claim = load_sample_claim(SAMPLE_CLAIM)
    assert claim.claim_id == "CLM-DEMO-001"
    assert claim.source_format == "sample_claim"
    assert claim.incident.incident_date == date(2026, 11, 17)
    assert claim.incident.description.startswith("Choc lateral gauche")
    assert claim.declared_amount_eur == 1850.0
    assert claim.policy.policy_id == "POL-SYN-001"
    assert claim.policy.coverages == ["dommages collision"]
    assert claim.policy.deductible_eur == 300.0
    assert claim.declared_at is not None
    assert len(claim.attachments) == 4
    assert all(a.exists for a in claim.attachments)
    assert claim.missing_attachments == []
    assert [a.attachment_type for a in claim.attachments] == ["image", "image", "image", "pdf"]


def test_parse_sample_estimate():
    est = parse_repair_estimate(ESTIMATE)
    assert est.reference == "DEV-001"
    assert est.vehicle_model == "modele fictif VC-01"
    assert est.damaged_zone == "aile avant gauche et portiere avant gauche"
    assert est.amount_eur == 1850.0
    assert est.estimate_date == date(2026, 11, 18)


def test_sample_evidence_store_valid_and_traceable():
    store = build_evidence_store(load_sample_claim(SAMPLE_CLAIM))
    ids = [e.evidence_id for e in store.evidences]
    assert len(ids) == len(set(ids)) == 11
    assert store.consistency.status == "consistent"
    assert store.fraud.score == 0.0 and store.fraud.signals == []
    by_id = {e.evidence_id: e for e in store.evidences}
    assert by_id["ev-form-incident-date"].attributes["incident_date"] == "2026-11-17"
    assert by_id["ev-form-incident-date"].source_ref == "claim.json#incident/date"
    assert by_id["ev-form-declared-amount"].source_ref == "claim.json#/incident/estimated_amount_eur"
    assert by_id["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850.0
    assert by_id["ev-pdf-estimate-amount"].source_ref == "repair-estimate.txt#Montant total TTC"
    assert by_id["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
    assert by_id["ev-pdf-estimate-reference"].attributes["reference"] == "DEV-001"
    assert by_id["ev-policy-coverage"].source_type == "contract"
    assert all(e.source_ref for e in store.evidences)
    images = {e.evidence_id: e for e in store.evidences if e.source_type == "image"}
    assert set(images) == {
        "ev-image-damage-left-side",
        "ev-image-damage-front-bumper",
        "ev-image-damage-rear-view",
    }
    left = images["ev-image-damage-left-side"]
    assert left.attributes["damage_detected"] is True
    assert left.source_ref == "damage-left-side.svg#portiere-avant-gauche"
    # Round trip and JSON-compatible dump.
    assert EvidenceStore.model_validate(store.model_dump(mode="json")) == store


def test_evidence_store_matches_official_schema_structure():
    schema = json.loads((REPO_ROOT / "contracts" / "evidence-store.schema.json").read_text(encoding="utf-8"))
    dumped = build_evidence_store(load_sample_claim(SAMPLE_CLAIM)).model_dump(mode="json")
    assert set(schema["required"]) <= set(dumped)
    assert set(dumped) <= set(schema["properties"])
    ev_schema = schema["properties"]["evidences"]["items"]
    for ev in dumped["evidences"]:
        assert set(ev_schema["required"]) <= set(ev)
        assert set(ev) <= set(ev_schema["properties"])
        assert ev["source_type"] in ev_schema["properties"]["source_type"]["enum"]
    assert dumped["domain"] in schema["properties"]["domain"]["enum"]
    assert dumped["consistency"]["status"] in schema["properties"]["consistency"]["properties"]["status"]["enum"]


# -------------------------------------------------------- synthetic claims
def test_normalize_all_four_official_claims():
    claims = {c.claim_id: c for c in load_synthetic_claims(CLAIMS, POLICIES)}
    assert list(claims) == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    expected = {
        "CLM-SYN-001": ("POL-SYN-AUTO-001", 300.0, ["collision_damage", "theft", "glass"], 1850.0, "collision"),
        "CLM-SYN-002": ("POL-SYN-AUTO-002", 500.0, ["collision_damage", "theft", "glass"], 4200.0, "collision"),
        "CLM-SYN-003": ("POL-SYN-AUTO-003", 750.0, ["collision_damage"], 9800.0, "collision"),
        "CLM-SYN-004": ("POL-SYN-AUTO-004", 0.0, ["third_party_liability"], 3100.0, "mechanical_failure"),
    }
    for cid, (pid, ded, cov, amount, itype) in expected.items():
        c = claims[cid]
        assert c.source_format == "synthetic_dataset"
        assert c.policy.policy_id == pid
        assert c.policy.deductible_eur == ded
        assert c.policy.coverages == cov
        assert c.declared_amount_eur == amount
        assert c.incident.incident_type == itype
        assert c.policy.effective_to == date(2026, 12, 31)
    assert claims["CLM-SYN-003"].policy.effective_from == date(2026, 6, 1)
    assert claims["CLM-SYN-001"].incident.incident_date == date(2026, 11, 17)


def test_official_claim_attachments_resolve_inside_data():
    claims = {c.claim_id: c for c in load_synthetic_claims(CLAIMS, POLICIES)}
    for claim in claims.values():
        assert claim.missing_attachments == []
        for att in claim.attachments:
            assert att.resolved_path.is_relative_to((REPO_ROOT / "data").resolve())
    assert [a.filename for a in claims["CLM-SYN-001"].attachments] == [
        "damage-left-side.svg",
        "repair-estimate.txt",
    ]
    assert claims["CLM-SYN-002"].repair_estimate_attachments == []


def test_load_synthetic_claim_by_id_and_unknown_id():
    assert load_synthetic_claim("CLM-SYN-003", CLAIMS, POLICIES).policy.policy_id == "POL-SYN-AUTO-003"
    with pytest.raises(IngestionError) as exc:
        load_synthetic_claim("CLM-NOPE", CLAIMS, POLICIES)
    assert exc.value.error_code == "invalid_input"


def test_load_policies_official():
    policies = load_policies(POLICIES)
    assert set(policies) == {f"POL-SYN-AUTO-00{i}" for i in range(1, 5)}
    assert policies["POL-SYN-AUTO-004"].deductible_eur == 0.0


def test_missing_repair_estimate_claim_002_is_ambiguous_not_fraud():
    claim = load_synthetic_claim("CLM-SYN-002", CLAIMS, POLICIES)
    store = build_evidence_store(claim)
    assert store.consistency.status == "ambiguous"
    assert "No repair estimate attachment provided." in store.consistency.issues
    assert store.fraud.score == 0.0 and store.fraud.signals == []
    assert not any(e.source_type == "pdf" for e in store.evidences)


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-003", "CLM-SYN-004"])
def test_other_official_claims_build_valid_stores(claim_id):
    store = build_evidence_store(load_synthetic_claim(claim_id, CLAIMS, POLICIES))
    assert store.claim_id == claim_id
    assert any(e.evidence_id == "ev-pdf-estimate-amount" for e in store.evidences)


def test_shared_estimate_is_ingested_neutrally_for_syn_003_and_004():
    """Ingestion records facts only; relevance judgement is a later (fraud) concern."""
    for cid in ("CLM-SYN-003", "CLM-SYN-004"):
        store = build_evidence_store(load_synthetic_claim(cid, CLAIMS, POLICIES))
        assert store.fraud.score == 0.0
        by_id = {e.evidence_id: e for e in store.evidences}
        assert by_id["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850.0


# ----------------------------------------------------- failure conditions
def test_missing_claim_file(tmp_path):
    with pytest.raises(IngestionError) as exc:
        load_sample_claim(tmp_path / "nope.json")
    assert exc.value.error_code == "invalid_input"


def test_malformed_json_sample_claim(tmp_path):
    p = tmp_path / "claim.json"
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(IngestionError) as exc:
        load_sample_claim(p)
    assert exc.value.error_code == "invalid_input" and "Malformed JSON" in exc.value.message


def test_malformed_json_synthetic_and_policies(tmp_path):
    good_claims, good_policies = synthetic_files(tmp_path, [synthetic_claim_dict()])
    bad = tmp_path / "bad.json"
    bad.write_text("[", encoding="utf-8")
    with pytest.raises(IngestionError):
        load_synthetic_claims(bad, good_policies)
    with pytest.raises(IngestionError):
        load_synthetic_claims(good_claims, bad)


def test_missing_policies_file(tmp_path):
    claims, _ = synthetic_files(tmp_path, [synthetic_claim_dict()])
    with pytest.raises(IngestionError) as exc:
        load_synthetic_claims(claims, tmp_path / "missing.json")
    assert exc.value.error_code == "invalid_input"


def test_unknown_policy_id(tmp_path):
    claims, policies = synthetic_files(tmp_path, [synthetic_claim_dict(policy_id="POL-UNKNOWN")])
    with pytest.raises(IngestionError) as exc:
        load_synthetic_claims(claims, policies)
    assert "Unknown policy_id" in exc.value.message


def test_duplicate_policy_and_claim_ids(tmp_path):
    claims, policies = synthetic_files(tmp_path, [synthetic_claim_dict()], [policy_dict(), policy_dict()])
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)
    claims, policies = synthetic_files(tmp_path, [synthetic_claim_dict(), synthetic_claim_dict()])
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)


def test_policy_effective_window_inverted(tmp_path):
    claims, policies = synthetic_files(
        tmp_path,
        [synthetic_claim_dict()],
        [policy_dict(effective_from="2026-12-31", effective_to="2026-01-01")],
    )
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)


@pytest.mark.parametrize("field", ["claim_id", "incident", "policy"])
def test_sample_claim_missing_required_fields(tmp_path, field):
    data = sample_dict()
    data.pop(field)
    p = write_json(tmp_path / "claim.json", data)
    with pytest.raises(IngestionError) as exc:
        load_sample_claim(p)
    assert exc.value.error_code == "invalid_input"


@pytest.mark.parametrize("inc_field", ["date", "description", "estimated_amount_eur"])
def test_sample_claim_missing_incident_fields(tmp_path, inc_field):
    data = sample_dict()
    data["incident"].pop(inc_field)
    p = write_json(tmp_path / "claim.json", data)
    with pytest.raises(IngestionError):
        load_sample_claim(p)


@pytest.mark.parametrize("claim_field", ["policy_id", "incident", "estimated_amount_eur"])
def test_synthetic_claim_missing_required_fields(tmp_path, claim_field):
    claim = synthetic_claim_dict()
    claim.pop(claim_field)
    claims, policies = synthetic_files(tmp_path, [claim])
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)


@pytest.mark.parametrize("bad_date", ["2026-13-45", "18/11/2026", 20261117, "", None, "2026-1-5"])
def test_invalid_incident_dates(tmp_path, bad_date):
    data = sample_dict()
    data["incident"]["date"] = bad_date
    with pytest.raises(IngestionError) as exc:
        load_sample_claim(write_json(tmp_path / "claim.json", data))
    assert exc.value.error_code == "invalid_input"

    claim = synthetic_claim_dict(incident={"date": bad_date, "description": "x"})
    claims, policies = synthetic_files(tmp_path, [claim])
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)


@pytest.mark.parametrize("bad_amount", [-100, True, False, "1850", None, [1]])
def test_invalid_declared_amounts(tmp_path, bad_amount):
    data = sample_dict()
    data["incident"]["estimated_amount_eur"] = bad_amount
    with pytest.raises(IngestionError):
        load_sample_claim(write_json(tmp_path / "claim.json", data))

    claims, policies = synthetic_files(tmp_path, [synthetic_claim_dict(estimated_amount_eur=bad_amount)])
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)


def test_invalid_deductible(tmp_path):
    claims, policies = synthetic_files(tmp_path, [synthetic_claim_dict()], [policy_dict(deductible_eur=-5)])
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)


def test_invalid_declared_at(tmp_path):
    data = sample_dict()
    data["declared_at"] = "yesterday"
    with pytest.raises(IngestionError):
        load_sample_claim(write_json(tmp_path / "claim.json", data))


def test_unsupported_domain(tmp_path):
    data = sample_dict()
    data["domain"] = "home"
    with pytest.raises(IngestionError):
        load_sample_claim(write_json(tmp_path / "claim.json", data))


def test_missing_attachment_flagged_and_strict_mode_raises(tmp_path):
    data = sample_dict()
    data["attachments"] = [{"type": "image", "path": "ghost.svg"}]
    p = write_json(tmp_path / "claim.json", data)
    claim = load_sample_claim(p)
    assert claim.attachments[0].exists is False
    assert [a.original_path for a in claim.missing_attachments] == ["ghost.svg"]

    store = build_evidence_store(claim)
    assert store.consistency.status == "ambiguous"
    assert "Missing referenced attachment: ghost.svg" in store.consistency.issues

    with pytest.raises(IngestionError) as exc:
        load_sample_claim(p, strict_attachments=True)
    assert exc.value.error_code == "invalid_input"
    with pytest.raises(IngestionError):
        build_evidence_store(claim, strict_attachments=True)


def test_missing_referenced_estimate_raises(tmp_path):
    data = sample_dict()
    data["attachments"] = [{"type": "pdf", "path": "gone.txt"}]
    claim = load_sample_claim(write_json(tmp_path / "claim.json", data))
    with pytest.raises(IngestionError) as exc:
        build_evidence_store(claim)
    assert exc.value.error_code == "invalid_input"


@pytest.mark.parametrize("bad", ["../../../../etc/passwd", "../../outside.svg", "C:\\Windows\\win.ini", "", "   "])
def test_path_traversal_and_bad_paths_rejected(tmp_path, bad):
    data = sample_dict()
    data["attachments"] = [{"type": "image", "path": bad}]
    with pytest.raises(IngestionError) as exc:
        load_sample_claim(write_json(tmp_path / "case" / "claim.json", data))
    assert exc.value.error_code == "invalid_input"

    claims, policies = synthetic_files(tmp_path, [synthetic_claim_dict(attachments=[bad])])
    with pytest.raises(IngestionError):
        load_synthetic_claims(claims, policies)


def test_synthetic_relative_sibling_attachment_allowed_within_root(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "pic.svg").write_text("<svg/>", encoding="utf-8")
    claims, policies = synthetic_files(tmp_path, [synthetic_claim_dict(attachments=["../shared/pic.svg"])])
    (claim,) = load_synthetic_claims(claims, policies)
    assert claim.attachments[0].exists and claim.attachments[0].attachment_type == "image"


# ------------------------------------------------------- estimate parser
def test_estimate_missing_file(tmp_path):
    with pytest.raises(IngestionError) as exc:
        parse_repair_estimate(tmp_path / "nope.txt")
    assert exc.value.error_code == "invalid_input"


@pytest.mark.parametrize("content", ["", "   \n\t\n"])
def test_estimate_empty_file(tmp_path, content):
    with pytest.raises(IngestionError) as exc:
        parse_repair_estimate(write_estimate(tmp_path, content))
    assert exc.value.error_code == "extraction_failed"


def test_estimate_binary_and_invalid_utf8(tmp_path):
    p = tmp_path / "bin.txt"
    p.write_bytes(b"\x00\x01\x02binary")
    with pytest.raises(IngestionError) as exc:
        parse_repair_estimate(p)
    assert exc.value.error_code == "extraction_failed"
    p.write_bytes(b"Reference: \xff\xfe\xfa")
    with pytest.raises(IngestionError) as exc:
        parse_repair_estimate(p)
    assert exc.value.error_code == "extraction_failed"


@pytest.mark.parametrize(
    "line_to_drop", ["Reference", "Zone", "Montant total TTC", "Date du devis"]
)
def test_estimate_missing_required_field(tmp_path, line_to_drop):
    text = "\n".join(l for l in GOOD_ESTIMATE.splitlines() if not l.startswith(line_to_drop))
    with pytest.raises(IngestionError) as exc:
        parse_repair_estimate(write_estimate(tmp_path, text))
    assert exc.value.error_code == "extraction_failed"


@pytest.mark.parametrize("bad_date", ["2026-13-45", "18/11/2026", "soon", "2026-2-3"])
def test_estimate_invalid_date(tmp_path, bad_date):
    text = GOOD_ESTIMATE.replace("2026-11-18", bad_date)
    with pytest.raises(IngestionError) as exc:
        parse_repair_estimate(write_estimate(tmp_path, text))
    assert exc.value.error_code == "extraction_failed"


@pytest.mark.parametrize("bad_amount", ["-100 EUR", "0 EUR", "abc", "12 34 EUR", "1850 USD", "1e3"])
def test_estimate_invalid_amount(tmp_path, bad_amount):
    text = GOOD_ESTIMATE.replace("100 EUR", bad_amount)
    with pytest.raises(IngestionError) as exc:
        parse_repair_estimate(write_estimate(tmp_path, text))
    assert exc.value.error_code == "extraction_failed"


@pytest.mark.parametrize("amount,expected", [("1850,50 EUR", 1850.5), ("99.9", 99.9), ("100 €", 100.0)])
def test_estimate_amount_formats_accepted(tmp_path, amount, expected):
    text = GOOD_ESTIMATE.replace("100 EUR", amount)
    assert parse_repair_estimate(write_estimate(tmp_path, text)).amount_eur == expected


def test_build_store_propagates_malformed_estimate(tmp_path):
    (tmp_path / "estimate.txt").write_text("garbage without fields", encoding="utf-8")
    data = sample_dict()
    data["attachments"] = [{"type": "pdf", "path": "estimate.txt"}]
    claim = load_sample_claim(write_json(tmp_path / "claim.json", data))
    with pytest.raises(IngestionError) as exc:
        build_evidence_store(claim)
    assert exc.value.error_code == "extraction_failed"
