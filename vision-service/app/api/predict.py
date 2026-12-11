from __future__ import annotations

from io import BytesIO
import logging
import warnings

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.inference.engine import InferenceBusyError, InferenceEngine
from app.schemas.prediction import PredictionResponse

router = APIRouter(prefix="/api/v1", tags=["inference"])
logger = logging.getLogger(__name__)


class InvalidImageError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def decode_image(data: bytes, max_pixels: int) -> Image.Image:
    if not data:
        raise InvalidImageError("empty_image")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as probe:
                if probe.format not in {"JPEG", "PNG"}:
                    raise InvalidImageError("unsupported_image_format")
                width, height = probe.size
                if width < 1 or height < 1 or width * height > max_pixels:
                    raise InvalidImageError("image_dimensions_exceeded")
                probe.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
                return image.convert("RGB")
    except InvalidImageError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise InvalidImageError("image_dimensions_exceeded") from None
    except (UnidentifiedImageError, OSError, ValueError):
        raise InvalidImageError("invalid_image") from None


async def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    chunks = bytearray()
    try:
        while True:
            remaining = max_bytes + 1 - len(chunks)
            chunk = await file.read(min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.extend(chunk)
            if len(chunks) > max_bytes:
                raise HTTPException(status_code=413, detail={"code": "image_too_large"})
        return bytes(chunks)
    finally:
        await file.close()


@router.post("/predict", response_model=PredictionResponse)
async def predict(request: Request, file: UploadFile = File(...)) -> PredictionResponse:
    engine = getattr(request.app.state, "inference_engine", None)
    if not isinstance(engine, InferenceEngine):
        raise HTTPException(status_code=503, detail={"code": "model_not_ready"})

    settings = get_settings()
    data = await _read_upload(file, settings.max_upload_bytes)
    try:
        image = await run_in_threadpool(decode_image, data, settings.max_image_pixels)
    except InvalidImageError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code}) from None
    try:
        return await run_in_threadpool(engine.predict, image)
    except InferenceBusyError:
        raise HTTPException(status_code=429, detail={"code": "inference_busy"}) from None
    except Exception as exc:
        logger.error("Vision inference failed; error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=500, detail={"code": "inference_failed"}) from None
