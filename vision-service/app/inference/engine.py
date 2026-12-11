from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import threading
import time
from typing import Any

from PIL import Image

from app.core.config import Settings
from app.schemas.prediction import CLASS_NAMES, DamageClass, Detection, PredictionResponse

MODEL_SHA256 = "42561b892842367a40c9d3644b5153694070c800287a6ae2ab815e8623bb6af1"
MODEL_VERSION = "vericlaim-v6"


class ModelLoadError(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class InferenceBusyError(RuntimeError):
    pass


def load_inference_engine(settings: Settings) -> "InferenceEngine":
    path = Path(settings.model_path)
    if not path.is_file():
        raise ModelLoadError("model_missing")
    try:
        digest = sha256(path.read_bytes()).hexdigest()
    except OSError:
        raise ModelLoadError("model_unreadable") from None
    if digest != MODEL_SHA256:
        raise ModelLoadError("model_checksum_mismatch")

    try:
        import torch
        from ultralytics import YOLO

        torch.set_num_threads(settings.cpu_threads)
        model = YOLO(str(path), task="detect")
        model.to("cpu")
        model.model.eval()
        names = model.names
        if isinstance(names, dict):
            actual_names = tuple(str(names[index]) for index in range(len(names)))
        else:
            actual_names = tuple(str(name) for name in names)
        if model.task != "detect" or actual_names != CLASS_NAMES:
            raise ModelLoadError("model_contract_mismatch")
    except ModelLoadError:
        raise
    except Exception:
        raise ModelLoadError("model_load_failed") from None
    return InferenceEngine(model, settings)


class InferenceEngine:
    """A process-local, CPU-only YOLO engine loaded once at service startup."""

    def __init__(self, model: Any, settings: Settings) -> None:
        self._model = model
        self._settings = settings
        self._slots = threading.BoundedSemaphore(settings.max_concurrent_inferences)

    def predict(self, image: Image.Image) -> PredictionResponse:
        if not self._slots.acquire(blocking=False):
            raise InferenceBusyError
        try:
            started = time.perf_counter()
            import torch

            with torch.inference_mode():
                results = self._model.predict(
                    image,
                    imgsz=self._settings.image_size,
                    conf=self._settings.confidence_threshold,
                    iou=self._settings.nms_iou_threshold,
                    max_det=self._settings.max_detections,
                    device="cpu",
                    verbose=False,
                )
            elapsed_ms = (time.perf_counter() - started) * 1000
            if len(results) != 1:
                raise ValueError("inference returned an unexpected number of results")
            result = results[0]
            detections: list[Detection] = []
            boxes = result.boxes
            if boxes is not None:
                xyxy = boxes.xyxy.detach().cpu().tolist()
                scores = boxes.conf.detach().cpu().tolist()
                class_ids = boxes.cls.detach().cpu().tolist()
                for coords, score, raw_class_id in zip(xyxy, scores, class_ids, strict=True):
                    if not float(raw_class_id).is_integer():
                        raise ValueError("inference returned a non-integral class id")
                    class_id = int(raw_class_id)
                    if class_id < 0 or class_id >= len(CLASS_NAMES):
                        raise ValueError("inference returned an unsupported class")
                    detections.append(
                        Detection(
                            class_id=class_id,
                            class_name=DamageClass(CLASS_NAMES[class_id]),
                            confidence=float(score),
                            bbox_xyxy=tuple(float(value) for value in coords),
                        )
                    )
            detections.sort(key=lambda item: (-item.confidence, item.class_id, item.bbox_xyxy))
            if len(detections) > self._settings.max_detections:
                detections = detections[: self._settings.max_detections]
            return PredictionResponse(
                status="success",
                model_version=MODEL_VERSION,
                image_width=image.width,
                image_height=image.height,
                inference_ms=elapsed_ms,
                detections=detections,
            )
        finally:
            self._slots.release()
