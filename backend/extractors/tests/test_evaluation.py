import asyncio
import json

from PIL import Image

from extractors.audio import AudioAgent
from extractors.damage import Detection, DetectionOutput, DetectorUnavailable
from extractors.evaluation.audio_eval import evaluate as evaluate_audio
from extractors.evaluation.metrics import cer, iou, match, normalize_text, prf, wer
from extractors.evaluation.quality_eval import calibrate, synthetic_scene
from extractors.evaluation.vehide import load_via
from extractors.evaluation.vision_eval import evaluate as evaluate_vision
from extractors.tests.test_audio import SPEECH, FakeWorkflow, declaration


# ------------------------------------------------------------------ metrics

def test_iou_and_greedy_matching():
    assert iou((0, 0, 1, 1), (0, 0, 1, 1)) == 1
    assert iou((0, 0, 0.5, 0.5), (0.5, 0.5, 1, 1)) == 0
    assert round(iou((0, 0, 0.5, 1), (0.25, 0, 0.75, 1)), 4) == 0.3333
    gold = [(0.1, 0.1, 0.3, 0.3), (0.6, 0.6, 0.9, 0.9)]
    pred = [(0.11, 0.1, 0.3, 0.31), (0.1, 0.1, 0.29, 0.3), (0.0, 0.7, 0.1, 0.8)]
    m = match(pred, gold)
    # One gold box cannot absorb two predictions; the far box is a false positive.
    assert (m.true_positives, m.false_positives, m.false_negatives) == (1, 2, 1)
    assert prf(1, 2, 1) == {"precision": 0.3333, "recall": 0.5, "f1": 0.4}
    assert prf(0, 0, 0) == {"precision": None, "recall": None, "f1": None}


def test_error_rates_keep_each_script():
    assert normalize_text("Choc LATÉRAL, au parking !") == "choc latéral au parking"
    assert normalize_text("حَادِث سَيَّارَة") == "حادث سيارة"  # Arabic diacritics dropped, letters kept
    assert wer("le choc latéral au parking", "le choc lateral au parking") == 0.2
    assert wer("a b c d", "a b c d") == 0
    assert wer("", "x") is None
    assert cer("abcd", "abed") == 0.25


# ------------------------------------------------------------------ VehiDE loader + detector harness

def _via(tmp_path):
    images = tmp_path / "image"
    images.mkdir()
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        Image.new("RGB", (200, 100), (120, 120, 120)).save(images / name)
    annotations = {
        "a.jpg1": {"filename": "a.jpg", "regions": [
            {"shape_attributes": {"name": "polygon", "all_points_x": [20, 60, 60, 20], "all_points_y": [10, 10, 50, 50]},
             "region_attributes": {"class": "mop_lom"}},
            {"shape_attributes": {"name": "rect", "x": 100, "y": 20, "width": 50, "height": 40},
             "region_attributes": {"class": "weird_label"}},
        ]},
        "b.jpg1": {"filename": "../b.jpg", "regions": []},  # directory parts are ignored
        "c.jpg1": {"filename": "missing.jpg", "regions": []},
        "bad": "not an entry",
    }
    path = tmp_path / "annos.json"
    path.write_text(json.dumps(annotations))
    return path, images


def test_via_annotations_become_normalized_gold_boxes(tmp_path):
    path, images = _via(tmp_path)
    gold = load_via(path, images)
    assert [g.path.name for g in gold.images] == ["a.jpg", "b.jpg"]
    a = gold.images[0]
    assert a.boxes == [(0.1, 0.1, 0.3, 0.5), (0.5, 0.2, 0.75, 0.6)]
    assert a.types == ["dent", None]
    assert dict(gold.unmapped) == {"weird_label": 1}
    assert dict(gold.skipped) == {"image_missing": 1, "malformed_entry": 1}


class FakeDetector:
    def __init__(self, outputs):
        self.outputs = list(outputs)

    async def detect(self, image):
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def test_detector_harness_scores_boxes_presence_and_types(tmp_path):
    path, images = _via(tmp_path)
    gold = load_via(path, images)
    found = DetectionOutput(True, [
        Detection("dent", "front_left_door", "minor", (0.1, 0.1, 0.3, 0.48), 0.9),
        Detection("scratch", "hood", "minor", (0.0, 0.8, 0.1, 0.9), 0.4),
    ], model="fake-detector", method="fake")
    report = asyncio.run(evaluate_vision(FakeDetector([found, DetectionOutput(True, [], model="fake-detector")]), gold))
    assert report["boxes"] == {"true_positives": 1, "false_positives": 1, "false_negatives": 1,
                               "precision": 0.5, "recall": 0.5, "f1": 0.5}
    assert report["image_damage_presence"]["tp"] == 1 and report["image_damage_presence"]["tn"] == 1
    assert report["damage_type_accuracy_on_matches"] == 1.0
    assert report["model"] == "fake-detector"


def test_detector_failures_are_counted_not_scored(tmp_path):
    path, images = _via(tmp_path)
    gold = load_via(path, images)
    report = asyncio.run(evaluate_vision(FakeDetector([DetectorUnavailable("down"), DetectorUnavailable("down")]), gold))
    assert report["failures"] == {"model_unavailable": 2}
    assert report["scored_images"] == 0
    assert report["boxes"]["precision"] is None


# ------------------------------------------------------------------ quality calibration

def test_quality_calibration_responds_monotonically():
    report = calibrate([synthetic_scene(0), synthetic_scene(1)])
    sharp = [row["sharpness_median"] for row in report["blur"]]
    assert sharp == sorted(sharp, reverse=True)  # more blur, lower sharpness
    assert report["blur"][0]["flagged_rate"] == 0 and report["blur"][-1]["flagged_rate"] == 1
    assert report["darken"][0]["flagged_rate"] == 1  # factor 0.1
    assert report["resolution"][0]["flagged_rate"] == 1 and report["resolution"][-1]["flagged_rate"] == 0


# ------------------------------------------------------------------ audio harness

def test_audio_harness_reports_error_rates_language_and_fields():
    workflow = FakeWorkflow(declaration())
    agent = AudioAgent(lambda r: SPEECH, lambda schema: workflow, lambda: "gemini-test")
    reference = declaration().transcript
    items = [
        {"audio": "a.wav", "reference": reference, "language": "ary", "fields": {"incident_date": "2026-11-17"}},
        {"audio": "b.wav", "reference": reference + " extra words here", "language": "fr"},
    ]
    report = asyncio.run(evaluate_audio(agent, items))
    assert report["statuses"] == {"success": 2}
    assert report["per_recording"][0]["wer"] == 0
    assert report["per_recording"][1]["wer"] > 0
    assert report["language_accuracy"] == 0.5
    assert report["expected_field_agreement"] == 1.0
