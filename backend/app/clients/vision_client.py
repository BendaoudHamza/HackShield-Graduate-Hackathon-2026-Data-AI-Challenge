import httpx
from pydantic import ValidationError

from app.core.config import get_settings
from app.processing.attachment_preparation import PreparedContent
from app.schemas.vision import VisionPrediction


class VisionClientError(RuntimeError):
    """Sanitized error returned by the Vision Service HTTP boundary."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class VisionServiceClient:
    """Async HTTP client for readiness and bounded image prediction requests."""

    async def get_health(self) -> dict[str, object]:
        settings = get_settings()
        url = f"{settings.vision_service_url.rstrip('/')}/ready"
        try:
            async with httpx.AsyncClient(timeout=settings.http_timeout) as client:
                response = await client.get(url)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ValueError("Vision health response must be a JSON object")
                return {"available": True, **payload}
        except httpx.HTTPStatusError as exc:
            return {"available": False, "status": "unavailable", "error": _status_error(exc.response.status_code)}
        except (httpx.HTTPError, ValueError):
            return {"available": False, "status": "unavailable", "error": "Vision service request failed."}

    async def predict(self, prepared: PreparedContent) -> VisionPrediction:
        if prepared.data is None or prepared.prepared_mime_type not in {"image/jpeg", "image/png"}:
            raise VisionClientError("unsupported_prepared_content", "Prepared image content is unsupported.")
        suffix = "jpg" if prepared.prepared_mime_type == "image/jpeg" else "png"
        settings = get_settings()
        url = f"{settings.vision_service_url.rstrip('/')}/api/v1/predict"
        try:
            async with httpx.AsyncClient(timeout=settings.vision_timeout_seconds) as client:
                response = await client.post(
                    url,
                    files={"file": (f"attachment.{suffix}", prepared.data, prepared.prepared_mime_type)},
                )
                response.raise_for_status()
                return VisionPrediction.model_validate(response.json())
        except httpx.TimeoutException:
            raise VisionClientError("vision_timeout", "Vision inference exceeded its configured time limit.") from None
        except httpx.HTTPStatusError as exc:
            code, message = _prediction_status_error(exc.response.status_code)
            raise VisionClientError(code, message) from None
        except httpx.HTTPError:
            raise VisionClientError("vision_unavailable", "Vision service could not be reached.") from None
        except (ValidationError, TypeError, ValueError):
            raise VisionClientError("invalid_vision_response", "Vision service response failed validation.") from None


def _status_error(status_code: int) -> str:
    if status_code == 503:
        return "Vision model is not ready."
    return "Vision service is unavailable."


def _prediction_status_error(status_code: int) -> tuple[str, str]:
    if status_code == 413:
        return "image_too_large", "Prepared image exceeds the Vision Service upload limit."
    if status_code == 422:
        return "invalid_image", "Prepared content is not a supported JPEG or PNG image."
    if status_code == 429:
        return "vision_busy", "Vision Service has reached its inference concurrency limit."
    if status_code == 503:
        return "model_not_ready", "Vision model is not ready."
    if status_code >= 500:
        return "vision_inference_failed", "Vision inference failed."
    return "vision_request_rejected", "Vision Service rejected the prediction request."
