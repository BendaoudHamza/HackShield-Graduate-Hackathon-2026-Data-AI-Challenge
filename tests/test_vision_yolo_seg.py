"""Tests for YOLO11s-seg ONNX inference, SHA-256 verification, pHash reuse, and VehiDE eval."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw

from vericlaim.config import get_settings
from vericlaim.eval import VehideEvaluator
from vericlaim.llm import LiteLLMClient
from vericlaim.orchestrator import VeriClaimOrchestrator
from vericlaim.schemas import (
    AttachmentRef,
    ClaimBundle,
    ConsistencyStatus,
    CoverageDecision,
    ErrorState,
    FraudRiskLevel,
    IncidentInfo,
    PolicyInfo,
    RouteDecision,
    validate_against_contract_schema,
)
from vericlaim.specialists import ImageDamageSpecialist
from vericlaim.vision import (
    VisionDetection,
    VisionModelIntegrityError,
    VisionPrediction,
    VisionThresholdConfig,
    YoloOnnxDamagePredictor,
    classify_support_and_severity,
    compute_image_hashes,
    hamming_distance_hex,
)
from vericlaim.vision.preprocessing import LetterboxMeta, compute_unpadded_mask_union


def _sample_policy() -> PolicyInfo:
    return PolicyInfo(
        policy_id="POL-VISION-01",
        effective_from="2026-01-01",
        effective_to="2026-12-31",
        coverage=["collision_damage", "glass"],
        deductible_eur=300.0,
    )


@pytest.mark.asyncio
async def test_onnx_sha256_verification_rejects_tampered_model(tmp_path: Path) -> None:
    src_dir = get_settings().vision_model_dir
    tampered_dir = tmp_path / "tampered_seg"
    shutil.copytree(src_dir, tampered_dir)

    manifest_path = tampered_dir / "model_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifacts"]["onnx_sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(VisionModelIntegrityError, match="SHA-256 mismatch"):
        YoloOnnxDamagePredictor(tampered_dir, verify_sha256=True)

    img_p = tmp_path / "car.jpg"
    im = Image.new("RGB", (240, 160), (200, 200, 200))
    ImageDraw.Draw(im).rectangle([30, 30, 200, 130], outline=(10, 10, 10), width=4)
    im.save(img_p)

    cfg = get_settings().model_copy(
        update={
            "offline_mode": True,
            "vision_local_enabled": True,
            "vision_backend": "yolo_seg",
            "vision_model_dir": tampered_dir,
            "vision_thresholds_path": tampered_dir / "vision_thresholds.json",
            "vision_verify_sha256": True,
        }
    )
    bundle = ClaimBundle(
        claim_id="CLM-TAMPER-TEST",
        estimated_amount_eur=1500.0,
        incident=IncidentInfo(date="2026-11-17", incident_type="collision"),
        policy=_sample_policy(),
        attachments=[AttachmentRef(declared_type="image", path=img_p, label="car.jpg")],
    )
    res = await ImageDamageSpecialist(LiteLLMClient(cfg), settings=cfg).extract(bundle)
    assert ErrorState.EXTRACTION_FAILED in res.error_states
    assert not res.evidences


def test_mask_union_removes_padding_and_avoids_double_counting() -> None:
    meta = LetterboxMeta(
        orig_w=800,
        orig_h=400,
        target_size=640,
        scale=0.8,
        pad_x=0,
        pad_y=160,
        new_w=640,
        new_h=320,
    )
    masks = np.zeros((2, 640, 640), dtype=bool)
    # Paint padding artifacts at y < 160 and y >= 480 (must be cropped off)
    masks[0, 0:240, 0:320] = True  # only y=[160..240) (80 rows) is valid ROI!
    masks[1, 200:520, 160:480] = True  # overlaps masks[0] on y=[200..240), x=[160..320)

    per_px, per_ratio, per_polys, union_px, union_ratio = compute_unpadded_mask_union(
        masks, meta, extract_polygons=True
    )
    assert 0 < union_ratio < sum(per_ratio)
    assert union_px < sum(per_px)
    assert len(per_polys[0]) >= 1
    assert all(0.0 <= pt[0] <= 1.0 and 0.0 <= pt[1] <= 1.0 for pt in per_polys[0][0])


def test_per_class_threshold_tier_and_severity_classification() -> None:
    cfg = VisionThresholdConfig(
        weak_classes=["scratch"],
        per_class_min_threshold={"scratch": 0.30, "broken_glass": 0.25},
        per_class_confirmed_threshold={"scratch": 0.45, "broken_glass": 0.35},
    )
    scratch_only = [
        VisionDetection(
            label="scratch",
            class_id=1,
            confidence=0.48,
            bbox_xyxy=[10.0, 10.0, 80.0, 40.0],
            mask_area_px=600,
            area_ratio=0.015,
            is_weak_class=True,
            is_confirmed_confidence=False,
            mask_polygon_norm=[],
        )
    ]
    tier_w, sev_w, req_w = classify_support_and_severity(scratch_only, 0.015, cfg)
    assert tier_w == "weak"
    assert sev_w == "minor"
    assert req_w is True

    glass_conf = [
        VisionDetection(
            label="broken_glass",
            class_id=3,
            confidence=0.78,
            bbox_xyxy=[20.0, 20.0, 300.0, 220.0],
            mask_area_px=25000,
            area_ratio=0.06,
            is_weak_class=False,
            is_confirmed_confidence=True,
            mask_polygon_norm=[],
        )
    ]
    tier_c, sev_c, req_c = classify_support_and_severity(glass_conf, 0.06, cfg)
    assert tier_c == "confirmed"
    assert sev_c == "severe"
    assert req_c is False

    tier_n, sev_n, req_n = classify_support_and_severity([], 0.0, cfg)
    assert (tier_n, sev_n, req_n) == ("none", "none", True)


@pytest.mark.asyncio
async def test_weak_scratch_and_confirmed_damage_orchestrator_routing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    jpg = tmp_path / "photo.jpg"
    im = Image.new("RGB", (320, 200), (215, 215, 215))
    ImageDraw.Draw(im).rectangle([30, 30, 280, 170], outline=(180, 30, 30), width=5)
    im.save(jpg, format="JPEG")

    est = tmp_path / "devis.txt"
    est.write_text(
        "Zone: portiere avant gauche\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    bundle = ClaimBundle(
        claim_id="CLM-TIER-ROUTE",
        estimated_amount_eur=1850.0,
        incident=IncidentInfo(date="2026-11-17", incident_type="collision", description="Choc"),
        policy=_sample_policy(),
        attachments=[
            AttachmentRef(declared_type="image", path=jpg, label="photo.jpg"),
            AttachmentRef(declared_type="pdf", path=est, label="devis.txt"),
        ],
        contract_path=get_settings().default_contract_path,
    )
    cfg = get_settings().model_copy(update={"offline_mode": True, "vision_local_enabled": True})

    # Case 1: Weak cosmetic scratch -> must escalate to HUMAN_REVIEW (C-03)
    def fake_weak(self: Any, raw: bytes) -> tuple[VisionPrediction, None]:
        return (
            VisionPrediction(
                backend="yolo11s_seg_onnx",
                model_architecture="yolo11s-seg",
                model_sha256="abc",
                orig_size=(320, 200),
                latency_ms=12.0,
                damage_detected=True,
                support_tier="weak",
                severity="minor",
                requires_vision_confirmation=True,
                top_confidence=0.42,
                total_mask_area_px=750,
                total_damage_area_pct=1.17,
                damage_classes=["scratch"],
                detections=[
                    VisionDetection(
                        label="scratch",
                        class_id=1,
                        confidence=0.42,
                        bbox_xyxy=[20.0, 20.0, 120.0, 80.0],
                        mask_area_px=750,
                        area_ratio=0.0117,
                        is_weak_class=True,
                        is_confirmed_confidence=False,
                        mask_polygon_norm=[[[0.1, 0.1], [0.4, 0.1], [0.4, 0.4]]],
                    )
                ],
            ),
            None,
        )

    monkeypatch.setattr(ImageDamageSpecialist, "_run_local_vision", fake_weak)
    res_weak = await VeriClaimOrchestrator(settings=cfg, persist=False).process_bundle(bundle)
    assert res_weak.decision.decision == CoverageDecision.UNDETERMINED
    assert res_weak.decision.route == RouteDecision.HUMAN_REVIEW
    assert "C-03" in res_weak.decision.citations

    # Case 2: Confirmed structural broken_glass -> COVERED / AUTOMATIC with deductible
    def fake_conf(self: Any, raw: bytes) -> tuple[VisionPrediction, None]:
        return (
            VisionPrediction(
                backend="yolo11s_seg_onnx",
                model_architecture="yolo11s-seg",
                model_sha256="abc",
                orig_size=(320, 200),
                latency_ms=12.0,
                damage_detected=True,
                support_tier="confirmed",
                severity="severe",
                requires_vision_confirmation=False,
                top_confidence=0.84,
                total_mask_area_px=6400,
                total_damage_area_pct=10.0,
                damage_classes=["broken_glass"],
                detections=[
                    VisionDetection(
                        label="broken_glass",
                        class_id=3,
                        confidence=0.84,
                        bbox_xyxy=[20.0, 20.0, 220.0, 150.0],
                        mask_area_px=6400,
                        area_ratio=0.10,
                        is_weak_class=False,
                        is_confirmed_confidence=True,
                        mask_polygon_norm=[[[0.1, 0.1], [0.7, 0.1], [0.7, 0.7]]],
                    )
                ],
            ),
            None,
        )

    monkeypatch.setattr(ImageDamageSpecialist, "_run_local_vision", fake_conf)
    res_ok = await VeriClaimOrchestrator(settings=cfg, persist=False).process_bundle(bundle)
    assert res_ok.evidence_store is not None
    validate_against_contract_schema(res_ok.evidence_store, cfg.schema_path)
    assert res_ok.decision.decision == CoverageDecision.COVERED
    assert res_ok.decision.route == RouteDecision.AUTOMATIC
    assert res_ok.decision.eligible_amount_eur == 1550.0
    assert {"C-01", "C-05"}.issubset(res_ok.decision.citations)


@pytest.mark.asyncio
async def test_yolo_det_fallback_and_phash_duplicate_fraud_detection(tmp_path: Path) -> None:
    # 1. Verify pHash perceptual robustness on re-saved JPEG + cross-claim SQLite duplicate alarm
    img_a = tmp_path / "claim_a.jpg"
    im = Image.new("RGB", (320, 220), (195, 205, 215))
    draw = ImageDraw.Draw(im)
    draw.rectangle([30, 40, 290, 180], fill=(90, 100, 120), outline=(25, 25, 30), width=6)
    draw.line([50, 60, 260, 160], fill=(200, 40, 40), width=5)
    im.save(img_a, format="JPEG", quality=92)

    img_b = tmp_path / "claim_b.jpg"
    im.resize((300, 206)).save(img_b, format="JPEG", quality=68)

    sha_a, ph_a = compute_image_hashes(img_a.read_bytes())
    sha_b, ph_b = compute_image_hashes(img_b.read_bytes())
    assert sha_a != sha_b
    assert hamming_distance_hex(ph_a, ph_b) <= 6

    db_path = tmp_path / "dup.sqlite3"
    est = tmp_path / "devis.txt"
    est.write_text(
        "Zone: portiere avant gauche\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    cfg = get_settings().model_copy(
        update={
            "offline_mode": True,
            "vision_local_enabled": True,
            "vision_backend": "yolo_det",
            "sqlite_path": db_path,
            "telemetry_path": tmp_path / "tel.jsonl",
        }
    )
    orch = VeriClaimOrchestrator(settings=cfg, persist=True)
    b1 = ClaimBundle(
        claim_id="CLM-DUP-1",
        estimated_amount_eur=1850.0,
        incident=IncidentInfo(date="2026-11-17", incident_type="collision"),
        policy=_sample_policy(),
        attachments=[
            AttachmentRef(declared_type="image", path=img_a, label="claim_a.jpg"),
            AttachmentRef(declared_type="pdf", path=est, label="devis.txt"),
        ],
        contract_path=cfg.default_contract_path,
    )
    res1 = await orch.process_bundle(b1)
    assert res1.evidence_store is not None
    img_ev1 = next(e for e in res1.evidence_store.evidences if e.source_type.value == "image")
    assert img_ev1.attributes["vision_backend"] == "yolo11s_det_onnx"

    b2 = b1.model_copy(
        update={
            "claim_id": "CLM-DUP-2",
            "attachments": [
                AttachmentRef(declared_type="image", path=img_b, label="claim_b.jpg"),
                AttachmentRef(declared_type="pdf", path=est, label="devis.txt"),
            ],
        }
    )
    res2 = await orch.process_bundle(b2)
    assert res2.evidence_store is not None
    assert res2.evidence_store.consistency.status == ConsistencyStatus.INCONSISTENT
    assert res2.decision.fraud_risk == FraudRiskLevel.HIGH
    assert res2.decision.route == RouteDecision.FRAUD_REVIEW
    assert any("reutilisation photo" in s.lower() for s in res2.decision.fraud_signals)


@pytest.mark.asyncio
async def test_real_vehide_image_end_to_end_and_evaluator_layout(tmp_path: Path) -> None:
    cfg = get_settings().model_copy(update={"offline_mode": True, "vision_local_enabled": True})
    val_dir = cfg.vehide_dataset_dir / "validation" / "validation"
    anno_path = cfg.vehide_dataset_dir / "0Val_via_annos.json"
    if not val_dir.is_dir() or not anno_path.exists():
        pytest.skip("Local VehiDE dataset directory not present.")

    # Pick one broken_glass validation photo directly from disk
    raw_annos = json.loads(anno_path.read_text(encoding="utf-8"))
    target_img: Path | None = None
    target_name = ""
    for entry in raw_annos.values():
        if not isinstance(entry, dict):
            continue
        fname = str(entry.get("name") or "")
        classes = {str(r.get("class", "")).lower() for r in entry.get("regions", [])}
        if "vo_kinh" in classes or "broken_glass" in classes:
            cand = val_dir / Path(fname).name
            if cand.is_file():
                target_img = cand
                target_name = cand.name
                break
    assert target_img is not None

    # End-to-end real ONNX inference through VeriClaimOrchestrator
    est = tmp_path / "devis.txt"
    est.write_text(
        "Zone: pare-brise\nMontant total TTC: 1400 EUR\nDate du devis: 2026-11-18\n",
        encoding="utf-8",
    )
    bundle = ClaimBundle(
        claim_id="CLM-REAL-SEG-E2E",
        estimated_amount_eur=1400.0,
        incident=IncidentInfo(
            date="2026-11-17",
            incident_type="collision",
            description="Bris vitre",
        ),
        policy=_sample_policy(),
        attachments=[
            AttachmentRef(declared_type="image", path=target_img, label=target_name),
            AttachmentRef(declared_type="pdf", path=est, label="devis.txt"),
        ],
        contract_path=cfg.default_contract_path,
    )
    res = await VeriClaimOrchestrator(settings=cfg, persist=False).process_bundle(bundle)
    assert res.evidence_store is not None
    validate_against_contract_schema(res.evidence_store, cfg.schema_path)
    img_ev = next(e for e in res.evidence_store.evidences if e.source_type.value == "image")
    assert img_ev.attributes["vision_backend"] == "yolo11s_seg_onnx"
    assert isinstance(img_ev.attributes["total_damage_area_pct"], float)
    assert img_ev.attributes["image_sha256"]
    assert img_ev.attributes["image_phash"]

    # Mini VehiDE-schema layout + negative control test in VehideEvaluator
    mini = tmp_path / "mini_vehide"
    (mini / "validation" / "validation").mkdir(parents=True)
    shutil.copy(target_img, mini / "validation" / "validation" / target_name)
    (mini / "0Val_via_annos.json").write_text(
        json.dumps(
            {
                "0": {
                    "name": target_name,
                    "regions": [{"class": "vo_kinh"}],
                }
            }
        ),
        encoding="utf-8",
    )
    neg_dir = tmp_path / "neg"
    neg_dir.mkdir()
    blank = Image.new("RGB", (240, 160), (200, 200, 200))
    ImageDraw.Draw(blank).rectangle([20, 20, 200, 140], outline=(40, 40, 40), width=4)
    blank.save(neg_dir / "clean_001.jpg")

    report = await VehideEvaluator(cfg).evaluate(
        vehide_dir=mini,
        limit=5,
        split="all",
        negative_dir=neg_dir,
        include_negative_controls=True,
    )
    assert report["status"] == "completed"
    assert report["images_evaluated"] == 1
    assert "broken_glass" in report["class_metrics"]
    assert report["negative_controls"]["status"] == "completed"
    assert report["negative_controls"]["images_evaluated"] == 1
