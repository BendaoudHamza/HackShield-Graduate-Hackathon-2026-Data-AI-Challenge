from pathlib import Path

import pytest

from app.agents.vision_agent import VisionAgent
from app.ingestion.classifier import FileClassification
from app.ingestion.models import PreparedAttachment
from app.processing.attachment_preparation import AttachmentPreparationError, PreparedContent
from app.schemas.classification import ClassificationResult, SemanticCategory
from app.schemas.vision import VisionPrediction


def _attachment(path: Path, source_ref: str = "claim/photo.png", file_format: str = "png") -> PreparedAttachment:
    path.write_bytes(b"attachment")
    return PreparedAttachment(
        source_ref=source_ref,
        declared_type="image",
        resolved_path=path,
        classification=FileClassification(file_format, "image/png", "image"),
    )


def _prediction(detections: list[dict[str, object]] | None = None) -> VisionPrediction:
    return VisionPrediction.model_validate(
        {
            "status": "success",
            "model_version": "vericlaim-v6",
            "image_width": 100,
            "image_height": 80,
            "inference_ms": 12.5,
            "detections": detections or [],
        }
    )


class FakeVisionClient:
    def __init__(self, result: VisionPrediction | Exception) -> None:
        self.result = result
        self.prepared: PreparedContent | None = None
        self.calls = 0

    async def predict(self, prepared: PreparedContent) -> VisionPrediction:
        self.calls += 1
        self.prepared = prepared
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.mark.asyncio
async def test_vision_agent_builds_stable_evidence_from_typed_detections(monkeypatch, tmp_path) -> None:
    import app.agents.vision_agent as module

    attachment = _attachment(tmp_path / "photo.png")
    prepared = PreparedContent(
        source_ref=attachment.source_ref,
        source_format="png",
        source_mime_type="image/png",
        prepared_format="png",
        prepared_mime_type="image/png",
        data=b"prepared-image",
    )
    monkeypatch.setattr(module, "prepare_attachment", lambda _attachment: prepared)
    client = FakeVisionClient(
        _prediction(
            [
                {"class_id": 1, "class_name": "dent", "confidence": 0.75, "bbox_xyxy": [2, 3, 20, 30]},
                {"class_id": 0, "class_name": "paint_scratch", "confidence": 0.9, "bbox_xyxy": [1, 2, 21, 31]},
            ]
        )
    )
    classification = ClassificationResult(
        source_ref=attachment.source_ref,
        status="success",
        category=SemanticCategory.VEHICLE_PHOTO,
        confidence=0.8,
        reason="vehicle image",
    )

    result = await VisionAgent(client).analyze(attachment, classification)
    repeated = await VisionAgent(FakeVisionClient(client.result)).analyze(attachment, classification)

    assert result.status == "success"
    assert len(result.evidence) == 2
    assert [item.claim for item in result.evidence] == [
        "The vision model detected a possible paint scratch.",
        "The vision model detected a possible dent.",
    ]
    assert [item.evidence_id for item in result.evidence] == [item.evidence_id for item in repeated.evidence]
    assert all(item.source_type == "image" and item.source_ref == attachment.source_ref for item in result.evidence)
    assert result.evidence[0].confidence == 0.9
    assert result.evidence[0].attributes["coordinate_space"] == "prepared_image_pixels"
    assert result.evidence[0].attributes["score_semantics"].startswith("un-calibrated")
    assert result.timings_ms["inference"] == 12.5
    assert client.prepared is prepared


@pytest.mark.asyncio
async def test_vision_agent_treats_no_detections_as_success(monkeypatch, tmp_path) -> None:
    import app.agents.vision_agent as module

    attachment = _attachment(tmp_path / "photo.png")
    monkeypatch.setattr(
        module,
        "prepare_attachment",
        lambda _attachment: PreparedContent(
            source_ref="claim/photo.png",
            source_format="png",
            source_mime_type="image/png",
            prepared_format="png",
            prepared_mime_type="image/png",
            data=b"png",
        ),
    )
    result = await VisionAgent(FakeVisionClient(_prediction())).analyze(attachment)
    assert result.status == "success"
    assert result.evidence == []
    assert result.errors == []


@pytest.mark.asyncio
async def test_vision_agent_routes_only_matching_successful_vehicle_classification(tmp_path) -> None:
    attachment = _attachment(tmp_path / "photo.png")
    client = FakeVisionClient(_prediction())
    wrong_category = ClassificationResult(
        source_ref=attachment.source_ref,
        status="success",
        category=SemanticCategory.INVOICE,
        confidence=0.7,
        reason="invoice",
    )
    skipped = await VisionAgent(client).analyze(attachment, wrong_category)
    assert skipped.status == "skipped"
    assert client.calls == 0

    mismatch = ClassificationResult(
        source_ref="another.png",
        status="success",
        category=SemanticCategory.VEHICLE_PHOTO,
        confidence=0.7,
        reason="vehicle",
    )
    failed = await VisionAgent(client).analyze(attachment, mismatch)
    assert failed.status == "failed"
    assert failed.errors[0].code == "source_reference_mismatch"
    assert client.calls == 0


@pytest.mark.asyncio
async def test_vision_agent_sanitizes_preparation_and_service_failures(monkeypatch, tmp_path) -> None:
    import app.agents.vision_agent as module
    from app.clients.vision_client import VisionClientError

    attachment = _attachment(tmp_path / "photo.png")
    monkeypatch.setattr(
        module,
        "prepare_attachment",
        lambda _attachment: (_ for _ in ()).throw(AttachmentPreparationError("invalid_image", "bad")),
    )
    preparation = await VisionAgent(FakeVisionClient(_prediction())).analyze(attachment)
    assert preparation.status == "failed"
    assert preparation.errors[0].code == "invalid_image"
    assert "bad" not in preparation.errors[0].message

    monkeypatch.setattr(
        module,
        "prepare_attachment",
        lambda _attachment: PreparedContent(
            source_ref="claim/photo.png",
            source_format="png",
            source_mime_type="image/png",
            prepared_format="png",
            prepared_mime_type="image/png",
            data=b"png",
        ),
    )
    service_result = await VisionAgent(FakeVisionClient(VisionClientError("vision_timeout", "timed out"))).analyze(attachment)
    assert service_result.status == "failed"
    assert service_result.errors[0].code == "vision_timeout"
    assert service_result.evidence == []
