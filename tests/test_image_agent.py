import json
import re
from base64 import b64decode, b64encode
from dataclasses import replace
from xml.etree import ElementTree as ET

import httpx
import pytest

from vericlaim.agents import IntakeNotProcessableError, image
from vericlaim.agents.ocr import OcrError, OcrResult, OcrUnavailableError
from vericlaim.config import DATA_DIR, Settings, get_settings
from vericlaim.consistency import audit_consistency
from vericlaim.contract import ContractAnalyzer
from vericlaim.fraud import replace_assessments, score_fraud
from vericlaim.intake import intake_claim, intake_file, load_policies
from vericlaim.models.decision import FraudRisk, IssueSeverity
from vericlaim.models.evidence import ConsistencyStatus, EvidenceStatus, SourceType
from vericlaim.pipeline import Orchestrator
from vericlaim.pipeline.store import assemble_store_dict
from vericlaim.validation import validate_evidence_store

SAMPLE = DATA_DIR / "sample-claim"
CLAIMS = DATA_DIR / "synthetic-dataset" / "claims.json"
LEFT, FRONT, REAR = ("damage-left-side.svg", "damage-front-bumper.svg", "damage-rear-view.svg")
IMAGE_CASES = [
    (LEFT, True, "left_side", ["portiere avant gauche"]),
    (FRONT, False, "front", ["pare-chocs avant"]),
    (REAR, False, "rear", ["arriere"]),
]
MINIMAL_PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGP4DwABAQEAsTj2FAAAAABJRU5ErkJggg==")
MINIMAL_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 16
ESTIMATE_ZONES = "ev-pdf-estimate-zones"
DESCRIPTION = "ev-form-description"


@pytest.fixture(scope="module")
def policies():
    return load_policies()


@pytest.fixture(scope="module")
def first_claim():
    return json.loads(CLAIMS.read_text())[0]


@pytest.fixture
def attachment_intake(tmp_path, policies, first_claim):
    def create(*attachments, description=None):
        names = []
        for name, data in attachments:
            (tmp_path / name).write_bytes(data)
            names.append(name)
        raw = {**first_claim, "attachments": names}
        if description:
            raw["incident"] = {**raw["incident"], "description": description}
        return intake_claim(raw, policies=policies, base_dir=tmp_path, allowed_root=tmp_path)

    return create


def diagram(title, description, color="#e11d48"):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80">'
            f'<title>{title}</title><desc>{description}</desc>'
            f'<rect x="20" y="25" width="60" height="40" fill="{color}"/></svg>').encode()


@pytest.mark.parametrize("filename, damaged, view, zones", IMAGE_CASES)
def test_official_svg_metadata(filename, damaged, view, zones):
    result = image.analyze_svg_metadata((SAMPLE / filename).read_bytes())
    assert result.method == "svg_metadata"
    assert (result.damaged, result.view, result.zones) == (damaged, view, zones)
    assert result.title and result.desc


@pytest.mark.parametrize("title, description, damaged, view, zones", [
    ("Dommage latéral", "Zone rouge sur l’aile avant gauche et la portière avant gauche.", True,
     "left_side", ["aile avant gauche", "portiere avant gauche"]),
    ("Right side view", "Damage to the right front door and the front right fender.", True,
     "right_side", ["portiere avant droite", "aile avant droite"]),
    ("Rear view", "No visible damage on the rear bumper.", False, "rear", ["pare-chocs arriere"]),
    ("Véhicule vu de l’arrière", "Carrosserie intacte.", False, "rear", ["arriere"]),
    ("Front view", "Vehicle diagram.", None, "front", ["avant"]),
])
def test_bilingual_metadata(title, description, damaged, view, zones):
    result = image.analyze_svg_metadata(diagram(title, description))
    assert (result.damaged, result.view, result.zones) == (damaged, view, zones)


def test_metadata_removed_before_rasterization(monkeypatch):
    svg = (SAMPLE / LEFT).read_bytes().replace(b'<rect y="520"', b'<g aria-labelledby="nested">'
                                              b'<title id="nested">Nested title</title><desc>Nested desc</desc>'
                                              b'</g><rect y="520"')
    open_svg = image.pymupdf.open
    opened = []

    def check_stream(*, stream, filetype):
        opened.append(stream)
        root = ET.fromstring(stream)
        assert filetype == "svg"
        assert all(element.tag.rsplit("}", 1)[-1] not in ("title", "desc") for element in root.iter())
        assert all("aria-labelledby" not in element.attrib for element in root.iter())
        assert any("Zone a analyser" in (element.text or "") for element in root.iter())
        return open_svg(stream=stream, filetype=filetype)

    monkeypatch.setattr(image.pymupdf, "open", check_stream)
    assert image.analyze_svg_pixels(svg, enable_ocr=False).damaged
    assert opened == [image.strip_svg_metadata(svg)]


@pytest.mark.parametrize("filename, damaged", [(LEFT, True), (FRONT, False), (REAR, False)])
def test_official_pixel_markers(filename, damaged, monkeypatch):
    monkeypatch.setattr(image, "ocr_image", lambda *args, **kwargs: pytest.fail("OCR was disabled"))
    result = image.analyze_svg_pixels((SAMPLE / filename).read_bytes(), enable_ocr=False)
    assert result.method == "synthetic_pixel_marker"
    assert result.damaged is damaged and result.metadata_stripped is True
    assert (result.red_pixel_count > 0) is damaged
    assert result.red_pixel_ratio == result.red_pixel_count / (1200 * 700)
    assert result.ocr_used is False and result.ocr_text is None


@pytest.mark.parametrize("color", ["#e11d48", "#dc2626"])
def test_solid_red_markers(color):
    result = image.analyze_svg_pixels(diagram("", "", color), enable_ocr=False)
    assert result.damaged is True and result.red_pixel_count == 60 * 40


@pytest.mark.parametrize("failure", [OcrUnavailableError, OcrError])
def test_ocr_failure_preserves_pixel_detection(monkeypatch, failure):
    def unavailable(*args, **kwargs):
        raise failure("OCR unavailable for test")

    monkeypatch.setattr(image, "ocr_image", unavailable)
    result = image.analyze_svg_pixels((SAMPLE / LEFT).read_bytes())
    assert result.damaged and result.red_pixel_count > 0
    assert result.ocr_available is False and result.ocr_used is False
    assert result.ocr_text is None and result.ocr_view is None and result.ocr_zones == []


def test_pixel_only_svg_with_ocr_caption(monkeypatch, attachment_intake):
    stripped = image.strip_svg_metadata((SAMPLE / FRONT).read_bytes())
    intake = attachment_intake(("diagram.svg", stripped))
    settings = replace(get_settings(), ocr_lang="eng", tesseract_cmd="local-tesseract")

    def caption(pixels, *, lang, tesseract_cmd):
        assert pixels.shape == (700, 1200, 3)
        assert (lang, tesseract_cmd) == ("eng", "local-tesseract")
        return OcrResult("VUE AVANT\nPare-chocs avant : aucun dommage notable", 0.9, 8)

    monkeypatch.setattr(image, "ocr_image", caption)
    detected, = image.extractor(settings).run(intake)
    assert detected.evidence_id == "ev-image-front-clear"
    assert detected.status == EvidenceStatus.OK and detected.confidence == 0.75
    assert detected.attributes["method"] == "synthetic_pixel_marker"
    assert detected.attributes["view"] == "front" and detected.attributes["zones"] == ["pare-chocs avant"]
    assert detected.attributes["level_b"]["ocr_used"] is True
    assert detected.attributes["level_b"]["ocr_zones"] == ["pare-chocs avant"]
    assert detected.attributes["ab_agreement"] is False

    no_caption, = image.run(intake, enable_ocr=False)
    assert no_caption.evidence_id == "ev-image-unknown-clear"
    assert no_caption.status == EvidenceStatus.LOW_QUALITY and no_caption.confidence == 0.65
    assert image.ab_agreement_rate([detected, no_caption]) is None


def test_agreement_and_svg_evidence_contract(policies):
    intake, = intake_file(SAMPLE / "claim.json", policies=policies)
    evidences = image.run(intake, enable_ocr=False)
    assert image.ab_agreement_rate(iter(evidences)) == 1.0
    assert len(evidences) == len(IMAGE_CASES)
    for evidence, (filename, damaged, view, zones) in zip(evidences, IMAGE_CASES, strict=True):
        view_slug = view.replace("_", "-")
        value = "damage" if damaged else "clear"
        assert evidence.evidence_id == f"ev-image-{view_slug}-{value}"
        assert evidence.source_ref == f"{filename}#{view_slug}"
        assert evidence.source_type == SourceType.IMAGE
        assert evidence.status == EvidenceStatus.OK and evidence.confidence == 0.90
        attrs = evidence.attributes
        assert attrs["method"] == "svg_metadata+synthetic_pixel_marker"
        assert (attrs["damaged"], attrs["view"], attrs["zone"], attrs["zones"]) == (damaged, view, zones[0], zones)
        assert attrs["ab_agreement"] is True
        assert attrs["level_a"]["damaged"] is damaged and attrs["level_b"]["damaged"] is damaged
    validate_evidence_store(assemble_store_dict(intake.claim_id, evidences))


@pytest.mark.parametrize("title, description, color, pixel_damaged", [
    ("Front view intact", "No damage on the front bumper.", "#e11d48", True),
    ("Front view damage", "Red marker on the front bumper.", "#d2a44e", False),
])
def test_svg_level_disagreement(title, description, color, pixel_damaged, attachment_intake):
    intake = attachment_intake(("tampered.svg", diagram(title, description, color)))
    evidence, = image.run(intake, enable_ocr=False)
    assert evidence.status == EvidenceStatus.LOW_QUALITY and evidence.confidence == 0.55
    assert evidence.attributes["ab_agreement"] is False
    assert evidence.attributes["reason"] == "Level A SVG metadata disagrees with Level B rendered pixel markers"
    assert evidence.attributes["level_a"]["damaged"] is not pixel_damaged
    assert evidence.attributes["level_b"]["damaged"] is pixel_damaged
    assert image.ab_agreement_rate([evidence]) == 0.0


def test_metadata_only_svg_when_rendering_fails(monkeypatch, attachment_intake):
    def render_failure(**kwargs):
        raise RuntimeError("renderer failed")

    monkeypatch.setattr(image.pymupdf, "open", render_failure)
    intake = attachment_intake((FRONT, (SAMPLE / FRONT).read_bytes()))
    evidence, = image.run(intake, enable_ocr=False)
    assert evidence.evidence_id == "ev-image-front-clear" and evidence.status == EvidenceStatus.LOW_QUALITY
    assert evidence.attributes["method"] == "svg_metadata"
    assert evidence.attributes["damaged"] is False and evidence.attributes["level_b"]["damaged"] is None
    assert "renderer failed" in evidence.attributes["reason"]
    assert image.ab_agreement_rate([evidence]) is None
    validate_evidence_store(assemble_store_dict(intake.claim_id, [evidence]))


def test_skipped_raster_and_corrupt_svg_remain_schema_valid(attachment_intake):
    intake = attachment_intake(("Photo.png", MINIMAL_PNG), ("Corrupt.svg", b'<svg><title>unclosed</svg>'))
    photo, corrupt = image.run(intake, enable_ocr=False)
    assert photo.evidence_id == "ev-image-photo-skipped" and photo.status == EvidenceStatus.SKIPPED
    assert photo.confidence == 0.0 and photo.source_type == SourceType.IMAGE
    assert photo.attributes["method"] == "offline_no_vision_llm" and photo.attributes["format"] == ".png"
    assert "human review" in photo.attributes["reason"]
    assert corrupt.evidence_id == "ev-image-corrupt" and corrupt.status == EvidenceStatus.EXTRACTION_FAILED
    assert corrupt.confidence == 0.0 and corrupt.attributes["reason"]
    assert image.ab_agreement_rate([photo, corrupt]) is None
    validate_evidence_store(assemble_store_dict(intake.claim_id, [photo, corrupt]))


def test_duplicate_views_get_distinct_ids(attachment_intake):
    front = (SAMPLE / FRONT).read_bytes()
    intake = attachment_intake(("first.svg", front), ("second.svg", front))
    evidences = image.run(intake, enable_ocr=False)
    assert [evidence.evidence_id for evidence in evidences] == ["ev-image-front-clear", "ev-image-front-i2-clear"]
    assert all(re.fullmatch(r"ev-image-(.+)-(damage|clear)", evidence.evidence_id) for evidence in evidences)
    assert [evidence.source_ref for evidence in evidences] == ["first.svg#front", "second.svg#front"]
    validate_evidence_store(assemble_store_dict(intake.claim_id, evidences))


def test_invalid_intake_raises(tmp_path, policies):
    intake = intake_claim({}, policies=policies, base_dir=tmp_path)
    assert not intake.can_proceed
    with pytest.raises(IntakeNotProcessableError):
        image.run(intake)


@pytest.fixture(scope="module")
def orchestrator():
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("VERICLAIM_EMBEDDING_MODEL", "none")
        analyzer = ContractAnalyzer.default()
    return Orchestrator(image_extractor=image.extractor(), contract_analyzer=analyzer)


@pytest.fixture(scope="module")
def official_cases(orchestrator):
    cases = orchestrator.process_file(CLAIMS) + orchestrator.process_file(SAMPLE / "claim.json")
    return {case.claim_id: case for case in cases}


@pytest.mark.parametrize("claim_id, status, score, risk, image_count", [
    ("CLM-SYN-001", ConsistencyStatus.CONSISTENT, 0.0, FraudRisk.LOW, 1),
    ("CLM-SYN-002", ConsistencyStatus.INCONSISTENT, 0.15, FraudRisk.UNKNOWN, 1),
    ("CLM-SYN-003", ConsistencyStatus.INCONSISTENT, 0.65, FraudRisk.HIGH, 1),
    ("CLM-SYN-004", ConsistencyStatus.INCONSISTENT, 0.0, FraudRisk.LOW, 0),
    ("CLM-DEMO-001", ConsistencyStatus.AMBIGUOUS, 0.0, FraudRisk.LOW, 3),
])
def test_official_claim_pipeline(official_cases, claim_id, status, score, risk, image_count):
    case = official_cases[claim_id]
    assert case.evidence_store is not None, case.errors
    store = validate_evidence_store(case.evidence_store)
    photos = store.by_source(SourceType.IMAGE)
    assert len(photos) == image_count
    consistency = audit_consistency(store)
    fraud = score_fraud(store, consistency)
    assert (consistency.status, fraud.score, fraud.risk) == (status, score, risk)
    validate_evidence_store(replace_assessments(store, consistency, fraud))

    if claim_id == "CLM-SYN-002":
        photo, = photos
        assert photo.evidence_id in {"ev-image-front-clear", "ev-image-front-bumper-clear"}
        assert photo.attributes["damaged"] is False
        assert store.get("ev-contract-c-03") is not None
        signal, = fraud.signals
        assert (signal.name, signal.evidence_ids) == ("damage_not_visible", [DESCRIPTION, photo.evidence_id])
    elif claim_id == "CLM-SYN-004":
        assert image.run(case.intake) == []
        pairs = {tuple(issue.evidence_ids) for issue in consistency.issues if issue.severity == IssueSeverity.MATERIAL}
        assert ("ev-form-declared-amount", "ev-pdf-estimate-amount") in pairs
        assert ("ev-form-incident-type", ESTIMATE_ZONES) in pairs
    elif claim_id == "CLM-DEMO-001":
        assert len({photo.evidence_id for photo in photos}) == 3
        assert store.get("ev-image-left-side-damage").attributes["zones"] == ["portiere avant gauche"]
        assert [issue.evidence_ids for issue in consistency.issues] == [["ev-form-missing-incident-type"]]


def test_demo_with_explicit_incident_type_is_consistent(orchestrator):
    raw = json.loads((SAMPLE / "claim.json").read_text())
    raw["incident"]["type"] = "collision"
    store = validate_evidence_store(orchestrator.process_claim(raw, base_dir=SAMPLE).evidence_store)
    consistency = audit_consistency(store)
    assert consistency.status == ConsistencyStatus.CONSISTENT and consistency.issues == []
    assert len(store.by_source(SourceType.IMAGE)) == 3
    fraud = score_fraud(store, consistency)
    assert fraud.score == 0.0 and fraud.risk == FraudRisk.LOW


def test_unrelated_intact_photo_is_inadequate_corroboration(orchestrator, first_claim):
    raw = {**first_claim, "attachments": [f"../sample-claim/{FRONT}", first_claim["attachments"][1]]}
    case = orchestrator.process_claim(raw, base_dir=CLAIMS.parent)
    store = validate_evidence_store(case.evidence_store)
    result = audit_consistency(store)
    assert result.status == ConsistencyStatus.AMBIGUOUS
    assert any("Inadequate visual corroboration" in issue.description
               and issue.evidence_ids == [ESTIMATE_ZONES, "ev-image-front-clear"] for issue in result.issues)
    assert score_fraud(store, result).score == 0.0


@pytest.mark.parametrize("zone, filename, photo_id, description", [
    ("pare-chocs avant", FRONT, "ev-image-front-clear", "Front bumper impact while parking."),
    ("pare-chocs arriere", LEFT, "ev-image-left-side-damage", "Rear bumper impact while parking."),
])
def test_conflicting_image_swaps(orchestrator, attachment_intake, zone, filename, photo_id, description):
    estimate = (SAMPLE / "repair-estimate.txt").read_bytes().replace(
        b"aile avant gauche et portiere avant gauche", zone.encode(),
    )
    intake = attachment_intake((filename, (SAMPLE / filename).read_bytes()), ("estimate.txt", estimate),
                               description=description)
    store = validate_evidence_store(orchestrator.process_claim(intake).evidence_store)
    consistency = audit_consistency(store)
    assert consistency.status == ConsistencyStatus.INCONSISTENT
    assert any(issue.severity == IssueSeverity.MATERIAL and issue.evidence_ids == [ESTIMATE_ZONES, photo_id]
               for issue in consistency.issues)
    fraud = score_fraud(store, consistency)
    assert fraud.score == 0.15
    signal, = fraud.signals
    assert (signal.name, signal.weight, signal.evidence_ids[1]) == ("damage_not_visible", 0.15, photo_id)
    assert signal.evidence_ids[0] == (DESCRIPTION if filename == FRONT else ESTIMATE_ZONES)


def vision_settings(tmp_path, **changes):
    return Settings(llm_api_key=None, llm_model=None, runs_dir=tmp_path, embedding_model=None,
                    vision_model="qwen2.5vl", **changes)


def fixed_reply(reply):
    calls = []

    def client(image_bytes, media_type, settings):
        calls.append((image_bytes, media_type, settings.vision_model))
        return reply

    client.calls = calls
    return client


def test_vision_photo_emits_standard_evidence_with_fixed_confidence(tmp_path, attachment_intake):
    intake = attachment_intake(("Photo.jpg", MINIMAL_JPEG))
    client = fixed_reply('```json\n{"damaged": true, "view": "front", "zones": ["Pare-chocs avant", "roof"], '
                         '"summary": "  Dented   front bumper. ", "confidence": 0.99}\n```')
    evidence, = image.run(intake, settings=vision_settings(tmp_path), vision_client=client)
    assert client.calls == [(MINIMAL_JPEG, "image/jpeg", "qwen2.5vl")]
    assert evidence.evidence_id == "ev-image-front-damage" and evidence.source_type == SourceType.IMAGE
    assert evidence.source_ref == "Photo.jpg#front"
    assert evidence.status == EvidenceStatus.OK and evidence.confidence == 0.65  # never the model's 0.99
    assert evidence.attributes == {
        "damaged": True, "view": "front", "zone": "pare-chocs avant", "zones": ["pare-chocs avant"],
        "method": "vision_llm:qwen2.5vl", "vision_summary": "Dented front bumper.", "local_endpoint": True,
        "format": ".jpg",
    }
    validate_evidence_store(assemble_store_dict(intake.claim_id, [evidence]))


def test_contradictory_vision_photo_is_a_material_conflict(tmp_path, orchestrator, attachment_intake):
    estimate = (SAMPLE / "repair-estimate.txt").read_bytes().replace(
        b"aile avant gauche et portiere avant gauche", b"pare-chocs avant",
    )
    intake = attachment_intake(("photo.png", MINIMAL_PNG), ("estimate.txt", estimate),
                               description="Front bumper impact while parking.")
    client = fixed_reply({"damaged": False, "view": "front", "zones": ["pare-chocs avant"]})
    pipeline = Orchestrator(image_extractor=image.extractor(vision_settings(tmp_path), vision_client=client),
                            contract_analyzer=orchestrator.contract_analyzer)
    store = validate_evidence_store(pipeline.process_claim(intake).evidence_store)
    photo = store.get("ev-image-front-clear")
    assert photo.confidence == 0.65 and photo.attributes["method"] == "vision_llm:qwen2.5vl"
    consistency = audit_consistency(store)
    assert consistency.status == ConsistencyStatus.INCONSISTENT
    assert any(issue.severity == IssueSeverity.MATERIAL and issue.evidence_ids == [ESTIMATE_ZONES, photo.evidence_id]
               for issue in consistency.issues)
    fraud = score_fraud(store, consistency)
    assert fraud.score == 0.15
    signal, = fraud.signals
    assert (signal.name, signal.weight, signal.evidence_ids) == ("damage_not_visible", 0.15, [DESCRIPTION, photo.evidence_id])


def _respond(response):
    def post(url, **kwargs):
        if isinstance(response, Exception):
            raise response
        code, body = response
        return httpx.Response(code, request=httpx.Request("POST", url), **body)
    return post


def _chat(content):
    return {"choices": [{"message": {"content": content}}]}


@pytest.mark.parametrize("response", [
    httpx.ReadTimeout("timed out"),
    httpx.ConnectError("connection refused"),
    (500, {"json": {"error": "boom"}}),
    (200, {"text": "not json"}),
    (200, {"json": {"choices": []}}),
    (200, {"json": _chat("The car looks fine to me.")}),
    (200, {"json": _chat('{"damaged": "yes", "view": "front", "zones": []}')}),
    (200, {"json": _chat('{"view": "front", "zones": ["avant"]}')}),
    (200, {"json": _chat('{"damaged": true, "view": "top", "zones": []}')}),
    (200, {"json": _chat('{"damaged": true, "view": "front", "zones": "avant"}')}),
    (200, {"json": _chat('[true]')}),
])
def test_vision_failures_fall_back_to_skipped(monkeypatch, tmp_path, attachment_intake, response):
    monkeypatch.setattr(image.httpx, "post", _respond(response))
    intake = attachment_intake(("Photo.png", MINIMAL_PNG))
    evidence, = image.run(intake, settings=vision_settings(tmp_path))
    assert evidence.evidence_id == "ev-image-photo-skipped" and evidence.status == EvidenceStatus.SKIPPED
    assert evidence.confidence == 0.0
    assert evidence.attributes["method"] == "vision_llm_fallback:qwen2.5vl"
    assert "human review" in evidence.attributes["reason"]
    validate_evidence_store(assemble_store_dict(intake.claim_id, [evidence]))


def test_unset_vision_model_keeps_offline_skip(monkeypatch, tmp_path, attachment_intake):
    monkeypatch.setattr(image.httpx, "post", _respond(AssertionError("no network call expected")))
    intake = attachment_intake(("Photo.png", MINIMAL_PNG))
    evidence, = image.run(intake, settings=replace(vision_settings(tmp_path), vision_model=None))
    assert evidence.evidence_id == "ev-image-photo-skipped" and evidence.confidence == 0.0
    assert evidence.attributes == {"status": EvidenceStatus.SKIPPED, "method": "offline_no_vision_llm",
                                   "format": ".png", "reason": image.RASTER_SKIPPED}


@pytest.mark.parametrize("base_url, api_key, url, auth, local", [
    (None, None, "http://127.0.0.1:11434/v1/chat/completions", None, True),
    ("http://localhost:11434/v1/", None, "http://localhost:11434/v1/chat/completions", None, True),
    ("https://api.example.test/v1", "sk-test", "https://api.example.test/v1/chat/completions", "Bearer sk-test", False),
])
def test_openai_compatible_request(monkeypatch, tmp_path, attachment_intake, base_url, api_key, url, auth, local):
    sent = {}

    def post(target, *, json, headers, timeout):
        sent.update(url=target, body=json, headers=headers, timeout=timeout)
        reply = _chat('{"damaged": false, "view": "left_side", "zones": ["left front door"]}')
        return httpx.Response(200, json=reply, request=httpx.Request("POST", target))

    monkeypatch.setattr(image.httpx, "post", post)
    settings = replace(vision_settings(tmp_path), llm_base_url=base_url, llm_api_key=api_key, vision_timeout_s=7.5)
    evidence, = image.run(attachment_intake(("photo.png", MINIMAL_PNG)), settings=settings)
    assert sent["url"] == url and sent["timeout"] == 7.5
    assert sent["headers"].get("Authorization") == auth
    assert sent["body"]["model"] == "qwen2.5vl"
    content = sent["body"]["messages"][1]["content"]
    assert content[1]["image_url"]["url"] == "data:image/png;base64," + b64encode(MINIMAL_PNG).decode()
    assert "JSON ONLY" in sent["body"]["messages"][0]["content"]
    assert evidence.evidence_id == "ev-image-left-side-clear"
    assert evidence.attributes["zones"] == ["portiere avant gauche"]
    assert evidence.attributes["local_endpoint"] is local
