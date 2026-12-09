"""Specialist agents: form, document, image (YOLO placeholder + SVG fallback), policy."""

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from vericlaim.agents import DocumentAgent, FormAgent, ImageAgent, PolicyAgent
from vericlaim.agents.document import parse_amount, parse_doc_date
from vericlaim.agents.image import ModelUnavailable, SvgMetadataReader, YoloDamageDetector
from vericlaim.config import SAMPLE_CLAIM
from vericlaim.intake import load_claim
from vericlaim.models import Attachment, ClaimInput, ErrorState

from conftest import make_pdf

ID_RE = re.compile(r"^ev-[a-z0-9-]+$")
ClaimLoader = Callable[[str], ClaimInput]


def _by_id(result) -> dict:
    return {e.evidence_id: e for e in result.evidences}


# --- form ---------------------------------------------------------------------------------------


def test_form_agent_format_b(syn_claim: ClaimLoader) -> None:
    result = FormAgent().run(syn_claim("CLM-SYN-003"))
    evs = _by_id(result)
    assert result.status.status == "ok"
    assert set(evs) == {
        "ev-form-incident-date",
        "ev-form-incident-type",
        "ev-form-declared-amount",
        "ev-form-description",
    }
    assert evs["ev-form-incident-date"].attributes["incident_date"] == "2026-11-25"
    assert evs["ev-form-declared-amount"].attributes["amount_eur"] == 9800
    assert evs["ev-form-description"].attributes["severity_words"] == ["major"]
    assert evs["ev-form-description"].attributes["severity_hint"] == "major"
    assert evs["ev-form-incident-date"].source_ref == "claims.json#CLM-SYN-003/incident/date"


def test_form_agent_format_a_has_declared_at(sample_claim: ClaimInput) -> None:
    evs = _by_id(FormAgent().run(sample_claim))
    assert "ev-form-declared-at" in evs
    assert "ev-form-incident-type" not in evs  # format A has no incident type
    assert evs["ev-form-incident-date"].source_ref == "claim.json#/incident/date"
    assert evs["ev-form-description"].attributes["zone_tags"] == ["left", "side"]


def test_form_agent_minor_severity(syn_claim: ClaimLoader) -> None:
    evs = _by_id(FormAgent().run(syn_claim("CLM-SYN-002")))
    assert evs["ev-form-description"].attributes["severity_hint"] == "minor"
    assert "front" in evs["ev-form-description"].attributes["zone_tags"]


# --- document -----------------------------------------------------------------------------------


def test_document_agent_extracts_estimate(syn_claim: ClaimLoader) -> None:
    result = DocumentAgent().run(syn_claim("CLM-SYN-001"))
    evs = _by_id(result)
    assert result.status.status == "ok", result.status
    assert evs["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850
    assert evs["ev-pdf-estimate-amount"].source_ref == "repair-estimate.txt#Montant total TTC"
    assert evs["ev-pdf-estimate-amount"].attributes["includes_vat"] is True
    assert evs["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
    assert evs["ev-pdf-estimate-zone"].attributes["zone"] == "aile avant gauche et portiere avant gauche"
    assert {"front", "left", "door", "wing"} <= set(evs["ev-pdf-estimate-zone"].attributes["zone_tags"])
    assert evs["ev-pdf-estimate-reference"].attributes["reference"] == "DEV-001"


def test_document_agent_skipped_without_document(syn_claim: ClaimLoader) -> None:
    result = DocumentAgent().run(syn_claim("CLM-SYN-002"))
    assert result.status.status == "skipped"
    assert result.evidences == []


def test_document_agent_reads_real_pdf(sample_dir_copy: Path) -> None:
    lines = [
        "Reference: DEV-777",
        "Zone: pare-chocs avant",
        "Montant total TTC: 2 450,50 EUR",
        "Date du devis: 19/11/2026",
    ]
    (sample_dir_copy / "estimate.pdf").write_bytes(make_pdf(lines))
    data = json.loads((sample_dir_copy / "claim.json").read_text(encoding="utf-8"))
    data["attachments"] = [{"type": "pdf", "path": "estimate.pdf"}]
    (sample_dir_copy / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    claim = load_claim(sample_dir_copy / "claim.json").claim
    assert claim is not None
    result = DocumentAgent().run(claim)
    evs = _by_id(result)
    assert result.status.status == "ok", result.status
    assert evs["ev-pdf-estimate-amount"].attributes["amount_eur"] == 2450.5
    assert evs["ev-pdf-estimate-amount"].attributes["format"] == "pdf"
    assert evs["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-19"
    assert evs["ev-pdf-estimate-reference"].attributes["reference"] == "DEV-777"


def test_document_agent_no_amount_is_extraction_failed(sample_dir_copy: Path) -> None:
    (sample_dir_copy / "repair-estimate.txt").write_text(
        "Reference: DEV-002\nZone: capot\n", encoding="utf-8"
    )
    claim = load_claim(sample_dir_copy / "claim.json").claim
    assert claim is not None
    result = DocumentAgent().run(claim)
    assert result.status.status == "failed"
    assert [e.state for e in result.status.errors] == [ErrorState.EXTRACTION_FAILED]
    assert "ev-pdf-estimate-reference" in _by_id(result)  # partial extraction is kept


def test_document_agent_unreadable_file(sample_dir_copy: Path) -> None:
    (sample_dir_copy / "repair-estimate.txt").write_bytes(b"\x00\x01\x02garbage")
    claim = load_claim(sample_dir_copy / "claim.json").claim
    assert claim is not None
    result = DocumentAgent().run(claim)
    assert result.status.status == "failed"
    assert result.status.errors[0].state == ErrorState.LOW_QUALITY


@pytest.mark.parametrize(
    ("raw", "value"),
    [("1850", 1850.0), ("1 850,00", 1850.0), ("1.850,00", 1850.0), ("1,850.00", 1850.0), ("18.5", 18.5)],
)
def test_parse_amount(raw: str, value: float) -> None:
    assert parse_amount(raw) == value


def test_parse_doc_date() -> None:
    assert str(parse_doc_date("2026-11-18")) == "2026-11-18"
    assert str(parse_doc_date("18/11/2026")) == "2026-11-18"
    assert parse_doc_date("2026-13-40") is None


# --- image --------------------------------------------------------------------------------------


def _svg_attachment(name: str) -> Attachment:
    return Attachment(kind="image", path=SAMPLE_CLAIM.parent / name, exists=True, readable=True)


@pytest.mark.parametrize(
    ("name", "severity", "zone"),
    [
        ("damage-left-side.svg", "moderate", "portiere avant gauche"),
        ("damage-front-bumper.svg", "none", "pare-chocs avant"),
        ("damage-rear-view.svg", "none", "carrosserie arriere"),
    ],
)
def test_svg_reader(name: str, severity: str, zone: str) -> None:
    ev = SvgMetadataReader().analyze(_svg_attachment(name), "ev-image-x")
    assert ev.attributes["severity"] == severity
    assert ev.attributes["damaged"] is (severity != "none")
    assert ev.attributes["zone"] == zone
    assert ev.attributes["method"] == "svg_text_metadata"
    assert ev.confidence <= 0.6


def test_image_agent_uses_fallback(sample_claim: ClaimInput, tmp_path: Path) -> None:
    agent = ImageAgent([YoloDamageDetector(tmp_path / "missing.pt"), SvgMetadataReader()])
    result = agent.run(sample_claim)
    evs = _by_id(result)
    assert result.status.status == "ok"
    assert "3/3 images analyzed (svg_text_metadata)" in result.status.detail
    assert set(evs) == {
        "ev-image-damage-left-side",
        "ev-image-damage-front-bumper",
        "ev-image-damage-rear-view",
    }
    assert evs["ev-image-damage-left-side"].attributes["damaged"] is True


def test_yolo_raises_model_unavailable_without_model(tmp_path: Path) -> None:
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xe0fake")
    detector = YoloDamageDetector(tmp_path / "no-model.pt")
    with pytest.raises(ModelUnavailable, match="model file not found"):
        detector.analyze(Attachment(kind="image", path=photo, exists=True, readable=True), "ev-image-photo")


def test_yolo_rejects_svg_even_with_model(tmp_path: Path) -> None:
    fake_model = tmp_path / "model.pt"
    fake_model.write_bytes(b"x")
    with pytest.raises(ModelUnavailable, match="not a raster image"):
        YoloDamageDetector(fake_model).analyze(_svg_attachment("damage-left-side.svg"), "ev-image-x")


def test_image_agent_photo_without_model_is_vision_unavailable(sample_dir_copy: Path, tmp_path: Path) -> None:
    (sample_dir_copy / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0fake jpeg")
    data = json.loads((sample_dir_copy / "claim.json").read_text(encoding="utf-8"))
    data["attachments"] = [{"type": "image", "path": "photo.jpg"}]
    (sample_dir_copy / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    claim = load_claim(sample_dir_copy / "claim.json").claim
    assert claim is not None
    result = ImageAgent([YoloDamageDetector(tmp_path / "none.pt"), SvgMetadataReader()]).run(claim)
    assert result.status.status == "vision_model_unavailable"
    assert result.evidences == [] and result.status.errors == []
    assert "photo(s) not analysed: photo.jpg" in result.status.detail
    assert "model file not found" in result.status.detail


def test_image_agent_skipped_without_images(syn_claim: ClaimLoader) -> None:
    assert ImageAgent().run(syn_claim("CLM-SYN-004")).status.status == "skipped"


# --- policy -------------------------------------------------------------------------------------


def test_policy_agent_pol_syn_auto_001(syn_claim: ClaimLoader) -> None:
    result = PolicyAgent().run(syn_claim("CLM-SYN-001"))
    evs = _by_id(result)
    assert result.status.status == "ok"
    assert set(evs) == {"ev-policy-period", "ev-policy-coverage", "ev-policy-deductible"}
    assert all(e.source_ref == "policies.json#POL-SYN-AUTO-001" for e in evs.values())
    assert evs["ev-policy-period"].attributes["incident_within_period"] is True
    assert evs["ev-policy-coverage"].attributes["incident_type_covered"] is True
    assert evs["ev-policy-deductible"].attributes["deductible_eur"] == 300


def test_policy_agent_mechanical_failure_not_covered(syn_claim: ClaimLoader) -> None:
    evs = _by_id(PolicyAgent().run(syn_claim("CLM-SYN-004")))
    assert evs["ev-policy-coverage"].attributes["incident_type_covered"] is False
    assert evs["ev-policy-coverage"].attributes["coverage_key"] is None


def test_policy_agent_fails_without_policy(syn_claim: ClaimLoader) -> None:
    claim = syn_claim("CLM-SYN-001").model_copy(update={"policy": None})
    result = PolicyAgent().run(claim)
    assert result.status.status == "failed"
    assert result.status.errors[0].state == ErrorState.INVALID_INPUT


# --- all agents ---------------------------------------------------------------------------------


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_all_evidence_ids_match_schema_pattern(syn_claim: ClaimLoader, claim_id: str) -> None:
    claim = syn_claim(claim_id)
    for agent in (FormAgent(), DocumentAgent(), ImageAgent(), PolicyAgent()):
        result = agent.run(claim)
        assert result.status.duration_ms >= 0
        assert all(ID_RE.match(e.evidence_id) for e in result.evidences)
