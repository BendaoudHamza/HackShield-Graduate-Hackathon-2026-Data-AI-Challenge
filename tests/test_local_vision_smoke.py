"""Test smoke opt-in avec le vrai modèle local shanexf/car-damage-yolo11m-ft.

Ignoré automatiquement lors des exécutions ``pytest`` standard hors ligne.
Pour l'exécuter explicitement lorsque les poids locaux ``damage_best.pt`` sont présents :
    $env:VERICLAIM_RUN_LOCAL_VISION_SMOKE="1"; uv run pytest -v tests/test_local_vision_smoke.py
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from vericlaim.adapters import EvidenceAdapter
from vericlaim.agents.image_analysis import (
    DEFAULT_MODEL_REPO_ID,
    DEFAULT_MODEL_REVISION,
    TARGET_DAMAGE_CLASSES,
    ImageAnalysisAgent,
    PretrainedCarDamageBackend,
    PretrainedCarDamageConfig,
    clear_pretrained_model_cache,
    resolve_model_weights_path,
)
from vericlaim.schemas.evidence import ConsistencyReport, Evidence, EvidenceStore, FraudAssessment

_RUN_SMOKE = os.environ.get("VERICLAIM_RUN_LOCAL_VISION_SMOKE", "").strip() == "1"
_WEIGHTS_PATH = resolve_model_weights_path()
_HAS_ULTRALYTICS = importlib.util.find_spec("ultralytics") is not None


@pytest.mark.skipif(
    not (_RUN_SMOKE and _WEIGHTS_PATH.is_file() and _HAS_ULTRALYTICS),
    reason=(
        "Opt-in local vision smoke test: requires VERICLAIM_RUN_LOCAL_VISION_SMOKE=1, "
        "installed ultralytics extra, and local damage_best.pt weights."
    ),
)
def test_local_pretrained_yolo11m_smoke_inference_and_reuse(tmp_path):
    clear_pretrained_model_cache()
    backend = PretrainedCarDamageBackend(
        PretrainedCarDamageConfig(model_path=_WEIGHTS_PATH, confidence_threshold=0.25)
    )
    agent = ImageAnalysisAgent(backend=backend)

    # Génère deux images raster locales propres pour vérifier l'inférence réelle et la réutilisation
    img_a = tmp_path / "smoke_a.jpg"
    canvas = Image.new("RGB", (640, 480), color=(210, 215, 220))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([100, 180, 540, 360], fill=(70, 80, 95))
    canvas.save(img_a, format="JPEG")

    img_b = tmp_path / "smoke_b.png"
    canvas.save(img_b, format="PNG")

    out_a = agent.analyze(img_a, source_ref="smoke_a.jpg")
    loaded_model_id = id(backend._model)
    assert backend._model is not None

    # Vérifie que le checkpoint réel expose bien les 6 classes attendues
    model_names = {str(v).lower() for v in backend._model.names.values()}
    assert set(TARGET_DAMAGE_CLASSES).issubset(model_names)

    out_b = agent.analyze(img_b, source_ref="smoke_b.png")
    # Instance de modèle strictement réutilisée entre deux images
    assert id(backend._model) == loaded_model_id

    for out in (out_a, out_b):
        assert out.model_name == DEFAULT_MODEL_REPO_ID
        assert out.model_version == DEFAULT_MODEL_REVISION
        assert out.is_synthetic_fixture is False
        assert out.severity == "unknown"
        assert out.vehicle_zone == "zone non identifiee"
        assert out.status in ("analyzed", "no_damage_detected", "uncertain")

    store = EvidenceStore(
        claim_id="CLM-SMOKE-01",
        domain="auto",
        evidences=[
            Evidence(
                evidence_id="ev-form-incident-date",
                source_type="form",
                source_ref="claim.json#incident/date",
                claim="Date déclarée : 2026-11-17.",
                confidence=1.0,
                attributes={"incident_date": "2026-11-17"},
            )
        ],
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=ConsistencyReport(status="consistent", issues=[]),
    )
    merged = EvidenceAdapter().merge_into_store(store, image_outputs=[out_a])
    assert any(ev.source_type == "image" for ev in merged.evidences)
