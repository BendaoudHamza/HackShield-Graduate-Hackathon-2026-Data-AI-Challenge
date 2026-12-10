"""Tests for the vector-drawing damage assessor."""

from pathlib import Path

import pytest

from vericlaim.agents.image_agent_svg import (
    BBox,
    Severity,
    VehicleViewKind,
    assess_drawing,
    damage_findings,
    infer_zone,
    is_alert_fill,
    overall_severity,
    parse_label_claims,
    parse_svg,
    process_vector_image,
    severity_from_ratio,
)
from vericlaim.contracts.claim import Attachment, AttachmentKind


def _attachment(path: Path, kind: AttachmentKind = AttachmentKind.IMAGE) -> Attachment:
    return Attachment(
        path=path,
        relative_path=path.name,
        kind=kind,
        exists=path.is_file(),
        size_bytes=path.stat().st_size if path.is_file() else None,
    )


def _mutated_svg(source: Path, target: Path, replacements: dict[str, str]) -> Path:
    text = source.read_text(encoding="utf-8")
    for old, new in replacements.items():
        assert old in text, f"fixture text not found: {old!r}"
        text = text.replace(old, new)
    target.write_text(text, encoding="utf-8")
    return target


def test_parses_sample_views(sample_claim_dir):
    for name, expected_view in (
        ("damage-left-side.svg", VehicleViewKind.SIDE),
        ("damage-front-bumper.svg", VehicleViewKind.FRONT),
        ("damage-rear-view.svg", VehicleViewKind.REAR),
    ):
        drawing = parse_svg(sample_claim_dir / name)
        assert drawing.view is expected_view
        assert drawing.body is not None


def test_body_selection_ignores_background_slabs(sample_claim_dir):
    drawing = parse_svg(sample_claim_dir / "damage-left-side.svg")

    assert drawing.body is not None
    assert drawing.body.bbox.x == pytest.approx(170.0)
    assert drawing.body.bbox.y == pytest.approx(245.0)
    assert drawing.body.bbox.width == pytest.approx(860.0)
    assert drawing.body.bbox.height == pytest.approx(215.0)


def test_detects_damage_overlay_on_side_view(sample_claim_dir):
    drawing = parse_svg(sample_claim_dir / "damage-left-side.svg")

    findings = damage_findings(drawing)

    assert len(findings) == 1
    assert findings[0].zone == "front_left_door"
    assert findings[0].severity is Severity.MODERATE
    assert findings[0].area_ratio == pytest.approx(0.0964)


def test_clean_views_have_no_findings(sample_claim_dir):
    for name in ("damage-front-bumper.svg", "damage-rear-view.svg"):
        drawing = parse_svg(sample_claim_dir / name)
        assert damage_findings(drawing) == []


def test_alert_fill_band():
    assert is_alert_fill("#dc4b4b")
    assert is_alert_fill("#a82222")
    assert is_alert_fill("#D94F3D")
    assert not is_alert_fill("#a9c5d6")
    assert not is_alert_fill("#f7f8f9")
    assert not is_alert_fill("#243746")
    assert not is_alert_fill(None)


@pytest.mark.parametrize(
    ("ratio", "expected"),
    [
        (0.0, Severity.NONE),
        (0.009, Severity.NONE),
        (0.02, Severity.LIGHT),
        (0.039, Severity.LIGHT),
        (0.07, Severity.MODERATE),
        (0.119, Severity.MODERATE),
        (0.2, Severity.SEVERE),
    ],
)
def test_severity_bands(ratio, expected):
    assert severity_from_ratio(ratio) is expected


def test_overall_severity_is_the_maximum():
    assert overall_severity([]) is Severity.NONE

    drawing_findings = damage_findings(parse_svg(Path("data/sample-claim/damage-left-side.svg")))
    assert overall_severity(drawing_findings) is Severity.MODERATE


def test_zone_inference_side_view(sample_claim_dir):
    drawing = parse_svg(sample_claim_dir / "damage-left-side.svg")

    assert infer_zone(drawing, BBox(x=200, y=300, width=60, height=80)) == "front_left_fender"
    assert infer_zone(drawing, BBox(x=500, y=300, width=60, height=80)) == "front_left_door"
    assert infer_zone(drawing, BBox(x=720, y=300, width=60, height=80)) == "rear_left_door"
    assert infer_zone(drawing, BBox(x=930, y=300, width=60, height=80)) == "rear_left_quarter"
    assert infer_zone(drawing, BBox(x=500, y=250, width=60, height=20)) == "roof"


def test_zone_inference_front_view(sample_claim_dir):
    drawing = parse_svg(sample_claim_dir / "damage-front-bumper.svg")

    assert infer_zone(drawing, BBox(x=500, y=210, width=80, height=30)) == "hood"
    assert infer_zone(drawing, BBox(x=500, y=295, width=80, height=30)) == "windshield"
    assert infer_zone(drawing, BBox(x=580, y=430, width=80, height=30)) == "front_bumper"
    assert infer_zone(drawing, BBox(x=255, y=430, width=40, height=30)) == "front_left_fender"


def test_zone_inference_rear_view(sample_claim_dir):
    drawing = parse_svg(sample_claim_dir / "damage-rear-view.svg")

    assert infer_zone(drawing, BBox(x=500, y=195, width=80, height=30)) == "trunk"
    assert infer_zone(drawing, BBox(x=580, y=430, width=80, height=30)) == "rear_bumper"
    assert infer_zone(drawing, BBox(x=250, y=430, width=40, height=30)) == "rear_left_quarter"


def test_label_claims_on_sample_drawings(sample_claim_dir):
    front = parse_svg(sample_claim_dir / "damage-front-bumper.svg")
    front_claims = parse_label_claims(front.labels)
    assert any(claim.kind == "none" and claim.zone == "front_bumper" for claim in front_claims)

    rear = parse_svg(sample_claim_dir / "damage-rear-view.svg")
    rear_claims = parse_label_claims(rear.labels)
    assert any(claim.kind == "none" and claim.zone == "body" for claim in rear_claims)

    side = parse_svg(sample_claim_dir / "damage-left-side.svg")
    side_claims = parse_label_claims(side.labels)
    assert any(claim.kind == "damage" for claim in side_claims)


def test_assess_clean_view_emits_clear_evidence(sample_claim_dir):
    drawing = parse_svg(sample_claim_dir / "damage-front-bumper.svg")

    result = assess_drawing(drawing, "damage-front-bumper.svg", set())

    assert result.notes == []
    assert result.severity is Severity.NONE
    assert result.confidence == 0.9
    assert [entry.evidence_id for entry in result.evidence] == ["ev-image-front-clear"]
    assert result.evidence[0].attributes["severity"] == "none"


def test_assess_damaged_view_emits_zone_evidence(sample_claim_dir):
    drawing = parse_svg(sample_claim_dir / "damage-left-side.svg")

    result = assess_drawing(drawing, "damage-left-side.svg", set())

    assert result.notes == []
    assert result.confidence == 0.9
    entry = result.evidence[0]
    assert entry.evidence_id == "ev-image-side-front-left-door"
    assert entry.attributes == {
        "view": "side",
        "zone": "front_left_door",
        "severity": "moderate",
        "area_ratio": pytest.approx(0.0964),
    }
    assert entry.source_type.value == "image"


def test_geometry_contradicting_no_damage_label_is_flagged(tmp_path, sample_claim_dir):
    mutated = _mutated_svg(
        sample_claim_dir / "damage-left-side.svg",
        tmp_path / "conflict.svg",
        {
            "Illustration synthetique d'un dommage lateral": "Vue laterale sans dommage",
            "Vehicule vu de cote avec une zone rouge sur la portiere avant gauche.": (
                "Vehicule vu de cote, aucun dommage notable."
            ),
        },
    )

    result = assess_drawing(parse_svg(mutated), "conflict.svg", set())

    assert result.findings
    assert result.confidence == 0.6
    assert any("contradiction" in note for note in result.notes)


def test_damage_label_without_geometry_is_flagged(tmp_path, sample_claim_dir):
    mutated = _mutated_svg(
        sample_claim_dir / "damage-front-bumper.svg",
        tmp_path / "claim.svg",
        {
            "Pare-chocs avant : aucun dommage notable": (
                "Dommage sur le pare-chocs avant"
            ),
        },
    )

    result = assess_drawing(parse_svg(mutated), "claim.svg", set())

    assert result.findings == []
    assert result.confidence == 0.6
    assert any("contradiction" in note for note in result.notes)
    assert [entry.evidence_id for entry in result.evidence] == ["ev-image-front-clear"]


def test_zone_agreement_raises_confidence(tmp_path, sample_claim_dir):
    mutated = _mutated_svg(
        sample_claim_dir / "damage-left-side.svg",
        tmp_path / "agree.svg",
        {
            "Illustration synthetique d'un dommage lateral": (
                "Dommage sur la portiere avant gauche"
            ),
        },
    )

    result = assess_drawing(parse_svg(mutated), "agree.svg", set())

    assert result.confidence == 0.93
    assert result.notes == []


def test_zone_disagreement_is_noted(tmp_path, sample_claim_dir):
    mutated = _mutated_svg(
        sample_claim_dir / "damage-left-side.svg",
        tmp_path / "disagree.svg",
        {
            "Illustration synthetique d'un dommage lateral": (
                "Dommage sur le pare-chocs avant"
            ),
        },
    )

    result = assess_drawing(parse_svg(mutated), "disagree.svg", set())

    assert result.findings
    assert any("different" in note for note in result.notes)


def test_evidence_ids_stay_unique_across_views(sample_claim_dir):
    taken: set[str] = set()
    drawing = parse_svg(sample_claim_dir / "damage-left-side.svg")

    first = assess_drawing(drawing, "a.svg", taken)
    second = assess_drawing(drawing, "b.svg", taken)

    assert first.evidence[0].evidence_id == "ev-image-side-front-left-door"
    assert second.evidence[0].evidence_id == "ev-image-side-front-left-door-2"


def test_unreadable_drawing_reports_low_quality(tmp_path):
    path = tmp_path / "broken.svg"
    path.write_bytes(b"<svg><path")

    result = process_vector_image(_attachment(path), set())

    assert [issue.code for issue in result.issues] == ["image_unreadable"]
    assert result.issues[0].state.value == "low_quality"


def test_non_image_attachment_is_rejected(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")

    result = process_vector_image(_attachment(path, AttachmentKind.DOCUMENT), set())

    assert [issue.code for issue in result.issues] == ["image_type_unsupported"]
