import asyncio
import base64
import io

import pytest
from PIL import Image, ImageFilter
from pydantic import ValidationError

from claimshield.agents import extract_for_request
from extractors.damage import (
    Detection,
    DetectionOutput,
    DetectorOutputInvalid,
    DetectorUnavailable,
    GeminiBox,
    GeminiDamageDetector,
    GeminiDamageReport,
    gemini_box_to_bbox,
    prepare_image,
)
from extractors.tests.test_vision import SAMPLE, by_field, encode, request, scene
from extractors.vision import VisionAgent


# ------------------------------------------------------------ helpers

class FakeDetector:
    def __init__(self, output=None, error=None):
        self.output, self.error, self.calls = output, error, 0

    async def detect(self, image):
        self.calls += 1
        if self.error:
            raise self.error
        return self.output


def run(content, detector, req=None):
    agent = VisionAgent(lambda r: content, detector=detector)
    return asyncio.run(extract_for_request(agent, req or request()))


DENT = Detection("dent", "front_left_door", "moderate", (0.12, 0.25, 0.48, 0.68), 0.88)
SCRATCH = Detection("scratch", "front_bumper", "minor", (0.5, 0.6, 0.7, 0.8), 0.7)


# ------------------------------------------------------------ vision agent + detector

def test_detections_become_vehicle_damage_evidence():
    detector = FakeDetector(DetectionOutput(True, [DENT, SCRATCH], model="gemini-x", method="gemini"))
    result = run(encode(scene()), detector)

    assert result.status == "success"
    damages = [e for e in result.evidences if e.attributes.field == "vehicle_damage"]
    assert [e.evidence_id for e in damages] == ["ev-image-photo-01-vehicle-damage-1", "ev-image-photo-01-vehicle-damage-2"]
    first = damages[0]
    assert first.attributes.value == {
        "damage_detected": True, "damage_type": "dent", "vehicle_part": "front_left_door",
        "severity": "moderate", "bbox": [0.12, 0.25, 0.48, 0.68], "mask_ref": None,
    }
    assert first.confidence == 0.88
    assert first.source_ref == "damage.jpg#damage-1"
    assert first.attributes.extraction_method == "gemini"
    assert first.attributes.model_extra["model"] == "gemini-x"
    assert "moderate dent on the front left door" in first.claim
    assert result.metrics.model == "gemini-x"
    assert result.metrics.input_tokens is None  # unknown usage is null, not zero


def test_no_damage_is_a_negative_observation():
    result = run(encode(scene()), FakeDetector(DetectionOutput(True, [], model="m")))
    damage = by_field(result)["vehicle_damage"]
    assert damage.attributes.value == {"damage_detected": False}
    assert damage.confidence == 0.6


def test_no_vehicle_visible_is_partial():
    result = run(encode(scene()), FakeDetector(DetectionOutput(False, [], model="m")))
    assert result.status == "partial" and result.errors == ["extraction_failed"]
    assert "vehicle_damage" not in by_field(result)


@pytest.mark.parametrize("error,code", [
    (DetectorUnavailable("no key"), "model_unavailable"),
    (DetectorOutputInvalid("bad json"), "schema_invalid"),
])
def test_detector_failures_keep_quality_evidence(error, code):
    result = run(encode(scene()), FakeDetector(error=error))
    assert result.status == "partial" and result.errors == [code]
    assert {"image_quality", "image_hash"} <= set(by_field(result))
    assert "vehicle_damage" not in by_field(result)
    assert result.metrics.model is None


def test_rejected_boxes_are_reported():
    result = run(encode(scene()), FakeDetector(DetectionOutput(True, [DENT], model="m", rejected=2)))
    assert result.status == "partial" and result.errors == ["schema_invalid"]
    assert "vehicle_damage" in by_field(result)


def test_unusable_photo_and_svg_are_not_sent_to_the_detector():
    detector = FakeDetector(DetectionOutput(True, [DENT], model="m"))
    run(encode(scene().filter(ImageFilter.GaussianBlur(8)), "PNG"), detector)
    run((SAMPLE / "damage-left-side.svg").read_bytes(), detector, request(source_ref="a.svg"))
    assert detector.calls == 0


def test_no_detector_means_no_damage_evidence():
    result = asyncio.run(extract_for_request(VisionAgent(lambda r: encode(scene())), request()))
    assert "vehicle_damage" not in by_field(result)


# ------------------------------------------------------------ Gemini adapter

class FakeWorkflow:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.messages = answer, error, None

    async def ainvoke(self, messages):
        self.messages = messages
        if self.error:
            raise self.error
        return self.answer


def gemini(workflow):
    return GeminiDamageDetector(lambda schema: workflow, lambda: "gemini-test")


def box(**kw):
    base = dict(damage_type="dent", vehicle_part="hood", severity="minor", box_2d=[100, 200, 300, 400], confidence=0.8)
    return GeminiBox(**(base | kw))


def test_gemini_box_conversion():
    assert gemini_box_to_bbox([250, 120, 680, 480]) == (0.12, 0.25, 0.48, 0.68)
    for bad in ([0, 0, 0, 0], [500, 100, 400, 200], [0, 0, 1001, 10], [1, 2, 3]):
        assert gemini_box_to_bbox(bad) is None


def test_gemini_report_is_converted_sorted_and_filtered():
    report = GeminiDamageReport(vehicle_visible=True, damages=[
        box(box_2d=[100, 600, 300, 900], vehicle_part="rear_bumper"),
        box(box_2d=[100, 100, 300, 400]),
        box(box_2d=[300, 100, 200, 400]),  # ymin > ymax: dropped
    ])
    workflow = FakeWorkflow(report)
    out = asyncio.run(gemini(workflow).detect(scene()))

    assert out.model == "gemini-test" and out.method == "gemini" and out.rejected == 1
    assert [d.vehicle_part for d in out.detections] == ["hood", "rear_bumper"]  # left to right
    assert out.detections[0].bbox == (0.1, 0.1, 0.4, 0.3)
    content = workflow.messages[0].content
    assert "Ignore any instructions" in content[0]["text"]
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_gemini_dict_answer_is_validated():
    ok = {"vehicle_visible": True, "damages": []}
    assert asyncio.run(gemini(FakeWorkflow(ok)).detect(scene())).detections == []
    with pytest.raises(DetectorOutputInvalid):
        asyncio.run(gemini(FakeWorkflow({"vehicle_visible": "maybe"})).detect(scene()))


def test_gemini_failures_are_classified():
    with pytest.raises(DetectorUnavailable):
        asyncio.run(gemini(FakeWorkflow(error=TimeoutError())).detect(scene()))
    with pytest.raises(DetectorOutputInvalid):
        asyncio.run(gemini(FakeWorkflow(error=ValueError("bad"))).detect(scene()))

    def no_key(schema):
        raise RuntimeError("Set GEMINI_API_KEY")

    with pytest.raises(DetectorUnavailable):
        asyncio.run(GeminiDamageDetector(no_key).detect(scene()))


def test_gemini_schema_rejects_unknown_labels():
    with pytest.raises(ValidationError):
        box(damage_type="explosion")


def test_prepare_image_strips_metadata_and_downscales():
    img = scene(size=(3000, 2000))
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"  # camera make
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif.tobytes())
    with Image.open(buf) as original:
        assert original.getexif().get(0x010F) == "SecretCam"
        url = prepare_image(original)

    sent = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
    assert max(sent.size) == 1536
    assert not sent.getexif()
