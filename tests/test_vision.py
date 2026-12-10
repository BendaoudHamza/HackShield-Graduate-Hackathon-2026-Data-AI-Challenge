import json
from pathlib import Path

import pytest

from vericlaim.ingestion import (
    build_evidence_store,
    load_sample_claim,
    load_synthetic_claim,
)
from vericlaim.schemas import ImageAnalysisResult, IngestionError
from vericlaim.vision import analyze_svg_image

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = REPO_ROOT / "data" / "sample-claim"
SYN_DIR = REPO_ROOT / "data" / "synthetic-dataset"
CLAIMS = SYN_DIR / "claims.json"
POLICIES = SYN_DIR / "policies.json"

SVG_HEAD = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'


def svg(tmp_path: Path, body: str, name: str = "img.svg") -> Path:
    p = tmp_path / name
    p.write_text(f"{SVG_HEAD}{body}</svg>", encoding="utf-8")
    return p


# ------------------------------------------------------ SVG officiels
def test_official_left_side():
    r = analyze_svg_image(SAMPLE_DIR / "damage-left-side.svg")
    assert r.zone == "portiere avant gauche"
    assert r.damage_detected is True
    assert r.severity == "moderate"
    assert r.confidence == 0.9
    assert "red_damage_overlay" in r.visual_cues


def test_official_front_bumper():
    r = analyze_svg_image(SAMPLE_DIR / "damage-front-bumper.svg")
    assert r.zone == "pare-chocs avant"
    assert r.damage_detected is False
    assert r.severity == "none"
    assert r.confidence == 0.88
    assert "red_damage_overlay" not in r.visual_cues


def test_official_rear_view():
    r = analyze_svg_image(SAMPLE_DIR / "damage-rear-view.svg")
    assert r.zone == "carrosserie arriere"
    assert r.damage_detected is False
    assert r.severity == "none"
    assert r.confidence == 0.88


# ------------------------------------------------- dossiers officiels
def _images(store):
    return {e.evidence_id: e for e in store.evidences if e.source_type == "image"}


def test_syn_001_image_evidence():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-001", CLAIMS, POLICIES))
    imgs = _images(store)
    ev = imgs["ev-image-damage-left-side"]
    assert ev.attributes["damage_detected"] is True
    assert ev.attributes["zone"] == "portiere avant gauche"
    assert store.consistency.status == "consistent"


def test_syn_002_image_without_estimate_is_ambiguous_not_fraud():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-002", CLAIMS, POLICIES))
    ev = _images(store)["ev-image-damage-front-bumper"]
    assert ev.attributes["damage_detected"] is False
    assert ev.attributes["zone"] == "pare-chocs avant"
    assert store.consistency.status == "ambiguous"
    assert store.fraud.score == 0.0


def test_syn_003_image_present_and_neutral():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-003", CLAIMS, POLICIES))
    assert "ev-image-damage-left-side" in _images(store)
    assert store.fraud.score == 0.0


def test_syn_004_has_no_images():
    store = build_evidence_store(load_synthetic_claim("CLM-SYN-004", CLAIMS, POLICIES))
    assert _images(store) == {}


# --------------------------------------------- généralisation (synthétique)
@pytest.mark.parametrize(
    "label,severity",
    [("Dommage grave", "severe"), ("Dommage leger", "minor"), ("Dommage", "moderate")],
)
def test_synthetic_severity_levels(tmp_path, label, severity):
    p = svg(tmp_path, f'<text>Zone : capot</text><text>{label}</text><rect fill="#ff0000"/>')
    r = analyze_svg_image(p)
    assert r.damage_detected is True
    assert r.severity == severity
    assert r.zone == "capot"


def test_ambiguous_text_negative_but_red_overlay(tmp_path):
    p = svg(tmp_path, '<text>Pare-chocs avant : aucun dommage notable</text><rect fill="#dc4b4b"/>')
    r = analyze_svg_image(p)
    assert r.damage_detected is None
    assert r.severity == "unknown"
    assert r.confidence == 0.5


def test_ambiguous_image_makes_store_ambiguous(tmp_path):
    (tmp_path / "amb.svg").write_text(
        f'{SVG_HEAD}<text>Capot : aucun dommage</text><rect fill="red"/></svg>', encoding="utf-8"
    )
    data = json.loads((SAMPLE_DIR / "claim.json").read_text(encoding="utf-8"))
    data["attachments"] = [{"type": "image", "path": "amb.svg"}]
    (tmp_path / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    (tmp_path / "repair-estimate.txt").write_text(
        (SAMPLE_DIR / "repair-estimate.txt").read_text(encoding="utf-8"), encoding="utf-8"
    )
    data["attachments"].append({"type": "pdf", "path": "repair-estimate.txt"})
    (tmp_path / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    store = build_evidence_store(load_sample_claim(tmp_path / "claim.json"))
    assert store.consistency.status == "ambiguous"
    assert any("ambigue" in i for i in store.consistency.issues)


def test_no_false_positive_on_negated_damage_words(tmp_path):
    r = analyze_svg_image(svg(tmp_path, "<text>Capot : sans dommage</text><rect/>"))
    assert r.damage_detected is False


def test_unknown_zone_fallback(tmp_path):
    r = analyze_svg_image(svg(tmp_path, "<text>sans dommage</text>"))
    assert r.zone == "zone non identifiee"
    assert r.confidence == 0.72


def test_no_usable_cues_is_ambiguous(tmp_path):
    r = analyze_svg_image(svg(tmp_path, "<text>Photo</text><rect/>"))
    assert r.damage_detected is None


def test_duplicate_filenames_get_unique_ids(tmp_path):
    for sub in ("a", "b"):
        (tmp_path / sub).mkdir()
        (tmp_path / sub / "photo.svg").write_text(
            f"{SVG_HEAD}<text>Capot : aucun dommage</text></svg>", encoding="utf-8"
        )
    data = json.loads((SAMPLE_DIR / "claim.json").read_text(encoding="utf-8"))
    data["attachments"] = [
        {"type": "image", "path": "a/photo.svg"},
        {"type": "image", "path": "b/photo.svg"},
    ]
    (tmp_path / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    store = build_evidence_store(load_sample_claim(tmp_path / "claim.json"))
    assert set(_images(store)) == {"ev-image-photo", "ev-image-photo-2"}


def test_missing_image_file_is_flagged_not_analyzed(tmp_path):
    data = json.loads((SAMPLE_DIR / "claim.json").read_text(encoding="utf-8"))
    data["attachments"] = [{"type": "image", "path": "ghost.svg"}]
    (tmp_path / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    store = build_evidence_store(load_sample_claim(tmp_path / "claim.json"))
    assert _images(store) == {}
    assert "Missing referenced attachment: ghost.svg" in store.consistency.issues


def test_custom_image_analyzer_injection():
    def fake(path, *, source_ref=None):
        return ImageAnalysisResult(
            source_ref=source_ref or "x",
            image_format="raster",
            zone="toit",
            damage_detected=True,
            severity="minor",
            confidence=0.6,
            summary="Analyse simulée.",
        )

    store = build_evidence_store(load_sample_claim(SAMPLE_DIR / "claim.json"), image_analyzer=fake)
    imgs = _images(store)
    assert len(imgs) == 3
    assert all(e.attributes["zone"] == "toit" for e in imgs.values())


def test_include_images_false():
    store = build_evidence_store(load_sample_claim(SAMPLE_DIR / "claim.json"), include_images=False)
    assert _images(store) == {}


def test_broken_image_propagates_error(tmp_path):
    (tmp_path / "bad.svg").write_text("<svg", encoding="utf-8")
    data = json.loads((SAMPLE_DIR / "claim.json").read_text(encoding="utf-8"))
    data["attachments"] = [{"type": "image", "path": "bad.svg"}]
    (tmp_path / "claim.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(IngestionError) as exc:
        build_evidence_store(load_sample_claim(tmp_path / "claim.json"))
    assert exc.value.error_code == "low_quality"


# -------------------------------------------------------------- erreurs
def test_missing_image(tmp_path):
    with pytest.raises(IngestionError) as exc:
        analyze_svg_image(tmp_path / "nope.svg")
    assert exc.value.error_code == "invalid_input"


@pytest.mark.parametrize("name", ["photo.jpg", "photo.png"])
def test_raster_rejected(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"\xff\xd8\xff")
    with pytest.raises(IngestionError) as exc:
        analyze_svg_image(p)
    assert exc.value.error_code == "extraction_failed"


def _raw(tmp_path, data: bytes) -> Path:
    p = tmp_path / "raw.svg"
    p.write_bytes(data)
    return p


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"  \n ",
        b"\x00\x01binary",
        b"\xff\xfe\xfa",
        b"<svg",
        b"<html><body/></html>",
        b'<svg xmlns="http://www.w3.org/2000/svg"></svg>',
        b'<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"><text>x</text></svg>',
    ],
)
def test_low_quality_inputs(tmp_path, data):
    with pytest.raises(IngestionError) as exc:
        analyze_svg_image(_raw(tmp_path, data))
    assert exc.value.error_code == "low_quality"
