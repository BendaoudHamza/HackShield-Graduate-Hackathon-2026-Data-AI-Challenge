"""Phase 4 tests: VehiDE VIA evaluation and 18-case held-out/perturbation/adversarial suite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from vericlaim.config import Settings, get_settings
from vericlaim.eval import EvaluationRunner, VehideEvaluator
from vericlaim.llm import LLMCallStats
from vericlaim.specialists.image_specialist import VisionDamageExtraction


@pytest.mark.asyncio
async def test_vehide_evaluator_handles_missing_dataset_gracefully(tmp_path: Path) -> None:
    evaluator = VehideEvaluator(get_settings())
    res = await evaluator.evaluate(vehide_dir=tmp_path, limit=5)
    assert res["status"] == "not_downloaded"
    assert res["images_evaluated"] == 0


@pytest.mark.asyncio
async def test_vehide_evaluator_scores_via_annotations_with_vision_llm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    img_dir = tmp_path / "image"
    img_dir.mkdir()
    img_path = img_dir / "car_001.jpg"
    im = Image.new("RGB", (240, 160), color=(215, 215, 215))
    draw = ImageDraw.Draw(im)
    draw.rectangle([30, 30, 170, 120], outline=(180, 30, 30), width=5)
    im.save(img_path)

    via_payload = {
        "car_001.jpg1234": {
            "filename": "car_001.jpg",
            "regions": [
                {"region_attributes": {"damage": "dent", "part": "door"}},
            ],
        }
    }
    (tmp_path / "0Val_via_annos.json").write_text(json.dumps(via_payload), encoding="utf-8")

    cfg = Settings(
        LLM_API_BASE="http://127.0.0.1:3001/v1",
        LLM_MODEL="auto",
        VERICLAIM_OFFLINE_MODE=False,
    )

    async def fake_vision(self: Any, **kwargs: Any) -> tuple[VisionDamageExtraction, LLMCallStats]:
        return (
            VisionDamageExtraction(
                zone="front left door",
                severity="moderate",
                damage_detected=True,
                summary="Moderate dent visible on front left door.",
                confidence=0.91,
            ),
            LLMCallStats(latency_ms=15.0, used_llm=True, routed_via="google/gemini-2.5-flash"),
        )

    monkeypatch.setattr("vericlaim.llm.LiteLLMClient.complete_structured", fake_vision)
    report = await VehideEvaluator(cfg).evaluate(vehide_dir=tmp_path, limit=10)

    assert report["status"] == "completed"
    assert report["images_evaluated"] == 1
    assert report["quality_pass_rate"] == 1.0
    assert report["damage_detection_recall"] == 1.0
    assert report["zone_match_rate"] == 1.0


@pytest.mark.asyncio
async def test_27_case_benchmark_and_stage_breakdown(tmp_path: Path) -> None:
    cfg = get_settings().model_copy(
        update={
            "offline_mode": True,
            "results_dir": tmp_path / "results",
        }
    )
    report = await EvaluationRunner(cfg).run(export_artifacts=True)
    summary = report["summary"]

    assert summary["total_cases"] == 27
    assert summary["synthetic_dev_cases"] == 4
    assert summary["held_out_and_perturbation_cases"] == 23
    assert summary["decision_accuracy"] == 1.0
    assert summary["core_route_accuracy"] == 1.0
    assert summary["held_out_route_accuracy"] == 1.0
    assert summary["invalid_citation_rate"] == 0.0
    assert 0.75 <= summary["fraud_f1"] < 1.0
    assert summary["mean_field_exact_accuracy"] == 1.0
    assert summary["ocr_scanned_pdf_pass_rate"] == 1.0
    assert len(report["threshold_sensitivity"]) == 3
    assert [t["threshold"] for t in report["threshold_sensitivity"]] == [0.4, 0.55, 0.7]
    assert report["rag_benchmark"]["total_clauses"] == 25
    assert report["rag_benchmark"]["recall_at_4"] >= 0.9
    assert "image" in report["stage_breakdown"]
    assert "blind_arbitrator" in report["stage_breakdown"]
    assert len(report["known_limits"]) >= 3
    assert (tmp_path / "results" / "eval_report.md").exists()
    assert (tmp_path / "results" / "eval_report.pdf").exists()
