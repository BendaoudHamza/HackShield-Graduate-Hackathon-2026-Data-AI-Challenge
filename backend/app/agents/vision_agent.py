"""Convert an explicit vehicle-image routing result into traceable detections."""

import asyncio
from dataclasses import dataclass
import hashlib
import time
from typing import Literal

from pydantic import ValidationError

from app.clients.vision_client import VisionClientError, VisionServiceClient
from app.ingestion.models import PreparedAttachment
from app.processing.attachment_preparation import (
    AttachmentPreparationError,
    PreparedContent,
    prepare_attachment,
)
from app.schemas.classification import ClassificationResult, SemanticCategory
from app.schemas.evidence import Evidence
from app.schemas.vision import VisionDamageClass, VisionDetection, VisionPrediction


@dataclass(frozen=True)
class VisionProcessingError:
    stage: str
    code: str
    message: str


@dataclass(frozen=True)
class VisionAgentResult:
    source_ref: str
    status: Literal["success", "failed", "skipped"]
    evidence: list[Evidence]
    errors: list[VisionProcessingError]
    timings_ms: dict[str, float]
    model_version: str | None = None


class VisionAgent:
    """Prepare an explicitly selected vehicle image and call the Vision Service."""

    def __init__(self, vision_client: VisionServiceClient | None = None) -> None:
        self._vision_client = vision_client or VisionServiceClient()

    async def analyze(
        self,
        attachment: PreparedAttachment,
        classification: ClassificationResult | None = None,
        *,
        prepared_content: PreparedContent | None = None,
    ) -> VisionAgentResult:
        started = time.perf_counter()
        timings: dict[str, float] = {}

        if classification is not None:
            if classification.source_ref != attachment.source_ref:
                return _failed(attachment.source_ref, "routing", "source_reference_mismatch", "Classification does not match the prepared source.")
            if classification.status != "success":
                return _failed(attachment.source_ref, "routing", "classification_failed", "Attachment classification did not succeed.")
            if classification.category != SemanticCategory.VEHICLE_PHOTO:
                return VisionAgentResult(
                    source_ref=attachment.source_ref,
                    status="skipped",
                    evidence=[],
                    errors=[],
                    timings_ms={"total": (time.perf_counter() - started) * 1000},
                )

        if attachment.classification.category != "image" or attachment.classification.file_format not in {"jpeg", "png", "svg"}:
            return _failed(attachment.source_ref, "routing", "unsupported_image_format", "Vision Agent supports JPEG, PNG, and securely prepared SVG images.")

        preparation_started = time.perf_counter()
        try:
            prepared = prepared_content
            if prepared is None:
                prepared = await asyncio.to_thread(prepare_attachment, attachment)
        except AttachmentPreparationError as exc:
            timings["preparation"] = (time.perf_counter() - preparation_started) * 1000
            return _failed(attachment.source_ref, "preparation", exc.code, "Image content could not be safely prepared.", timings, started)
        except (OSError, TypeError, ValueError):
            timings["preparation"] = (time.perf_counter() - preparation_started) * 1000
            return _failed(attachment.source_ref, "preparation", "attachment_preparation_failed", "Image content could not be prepared.", timings, started)
        timings["preparation"] = (time.perf_counter() - preparation_started) * 1000
        if prepared.source_ref != attachment.source_ref:
            return _failed(attachment.source_ref, "preparation", "source_reference_mismatch", "Prepared image does not match the selected source.", timings, started)
        if prepared.data is None or prepared.prepared_format not in {"jpeg", "png"}:
            return _failed(attachment.source_ref, "preparation", "unsupported_prepared_content", "Prepared image content is unsupported.", timings, started)

        request_started = time.perf_counter()
        try:
            prediction = await self._vision_client.predict(prepared)
            if not isinstance(prediction, VisionPrediction):
                prediction = VisionPrediction.model_validate(prediction)
        except VisionClientError as exc:
            timings["service_request"] = (time.perf_counter() - request_started) * 1000
            return _failed(attachment.source_ref, "vision_service", exc.code, str(exc), timings, started)
        except (ValidationError, TypeError, ValueError):
            timings["service_request"] = (time.perf_counter() - request_started) * 1000
            return _failed(attachment.source_ref, "vision_service", "invalid_vision_response", "Vision Service output failed contract validation.", timings, started)
        except Exception:
            timings["service_request"] = (time.perf_counter() - request_started) * 1000
            return _failed(attachment.source_ref, "vision_service", "vision_request_failed", "Vision Service request failed.", timings, started)
        timings["service_request"] = (time.perf_counter() - request_started) * 1000
        timings["inference"] = prediction.inference_ms

        evidence = _build_evidence(attachment.source_ref, prepared, prediction)
        timings["total"] = (time.perf_counter() - started) * 1000
        return VisionAgentResult(
            source_ref=attachment.source_ref,
            status="success",
            evidence=evidence,
            errors=[],
            timings_ms=timings,
            model_version=prediction.model_version,
        )


def _build_evidence(source_ref: str, prepared: PreparedContent, prediction: VisionPrediction) -> list[Evidence]:
    detections = sorted(
        prediction.detections,
        key=lambda item: (-item.confidence, item.class_id, item.bbox_xyxy),
    )
    source_digest = hashlib.sha256(source_ref.encode("utf-8")).hexdigest()
    evidence: list[Evidence] = []
    for index, detection in enumerate(detections, start=1):
        label = _human_label(detection.class_name)
        evidence.append(
            Evidence(
                evidence_id=f"ev-image-{source_digest}-det-{index:03d}",
                source_type="image",
                claim=f"The vision model detected a possible {label}.",
                confidence=detection.confidence,
                source_ref=source_ref,
                attributes={
                    "damage_class": detection.class_name.value,
                    "class_id": detection.class_id,
                    "bbox_xyxy": list(detection.bbox_xyxy),
                    "coordinate_space": "prepared_image_pixels",
                    "image_width": prediction.image_width,
                    "image_height": prediction.image_height,
                    "original_format": prepared.source_format,
                    "prepared_format": prepared.prepared_format,
                    "model_version": prediction.model_version,
                    "score_semantics": "un-calibrated detector confidence; not a damage probability",
                },
            )
        )
    return evidence


def _human_label(damage_class: VisionDamageClass) -> str:
    return {
        VisionDamageClass.PAINT_SCRATCH: "paint scratch",
        VisionDamageClass.DENT: "dent",
        VisionDamageClass.TEAR: "tear",
        VisionDamageClass.MISSING_PART: "missing part",
        VisionDamageClass.BROKEN_LIGHT: "broken light",
        VisionDamageClass.PUNCTURE: "puncture",
        VisionDamageClass.BROKEN_GLASS: "broken glass",
    }[damage_class]


def _failed(
    source_ref: str,
    stage: str,
    code: str,
    message: str,
    timings: dict[str, float] | None = None,
    started: float | None = None,
) -> VisionAgentResult:
    result_timings = dict(timings or {})
    if started is not None:
        result_timings["total"] = (time.perf_counter() - started) * 1000
    return VisionAgentResult(
        source_ref=source_ref,
        status="failed",
        evidence=[],
        errors=[VisionProcessingError(stage=stage, code=code, message=message)],
        timings_ms=result_timings,
    )
