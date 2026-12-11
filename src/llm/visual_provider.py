"""Image-modality analysis using LiteLLM and Gemini."""

import base64
import mimetypes
import os
from pathlib import Path
import warnings

import cairosvg
from litellm import completion

from src.llm.common import parse_evidence_candidates, response_text
from src.prompts import get_image_modality_sys_prompt
from src.schemas import EvidenceCandidate, SourceType

DEFAULT_MODEL = "gemini/gemini-3.5-flash-lite"
ALLOWED_MODELS = (
    DEFAULT_MODEL,
    "gemini/gemini-3.8-flash",
    "gemini/gemini-3.5-flash",
)
SUPPORTED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/heic",
    "image/heif",
    "image/svg+xml",
}


def image_to_data_url(path: Path) -> str:
    """Encode a supported local image, rasterizing SVG files to PNG."""
    if not path.is_file():
        raise FileNotFoundError(f"Image file does not exist: {path}")

    mime_type, _ = mimetypes.guess_type(path.name)
    if mime_type not in SUPPORTED_IMAGE_TYPES:
        supported_types = ", ".join(sorted(SUPPORTED_IMAGE_TYPES))
        raise ValueError(
            f"Unsupported image type for {path.name!r}. "
            f"Supported types: {supported_types}."
        )

    image_bytes = path.read_bytes()
    if mime_type == "image/svg+xml":
        image_bytes = cairosvg.svg2png(bytestring=image_bytes, unsafe=False)
        mime_type = "image/png"

    encoded_image = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded_image}"


class ImageAnalyzer:
    """Describe visible vehicle damage without making a claim decision."""

    def __init__(
        self,
        model: str | None = None,
        sys_prompt: str | None = None,
        api_key: str | None = None,
    ) -> None:
        """Configure the image model and its Gemini API key."""
        configured_model = model or os.getenv("IMAGE_MODEL")
        if (
            model is None
            and configured_model is not None
            and configured_model not in ALLOWED_MODELS
        ):
            warnings.warn(
                f"Unsupported IMAGE_MODEL {configured_model!r}; using "
                f"{DEFAULT_MODEL!r}.",
                stacklevel=2,
            )
            configured_model = None
        self.model = configured_model or DEFAULT_MODEL
        if self.model not in ALLOWED_MODELS:
            raise ValueError(
                f"Unsupported image model {self.model!r}. "
                f"Allowed models: {', '.join(ALLOWED_MODELS)}."
            )

        self.api_key = (
            os.getenv("GEMINI_API_KEY") if api_key is None else api_key
        )
        if not self.api_key:
            raise ValueError(
                "Gemini API key is required; set GEMINI_API_KEY or pass api_key."
            )

        self.sys_prompt = sys_prompt or get_image_modality_sys_prompt()

    def analyze(
        self,
        image_path: str | Path,
        source_ref: str | None = None,
        *,
        source_type: SourceType,
    ) -> list[EvidenceCandidate]:
        """Analyze an image and return validated, source-grounded evidence."""
        path = Path(image_path)
        image_data_url = image_to_data_url(path)
        reference = source_ref or path.name

        response = completion(
            model=self.model,
            api_key=self.api_key,
            messages=[
                {"role": "system", "content": self.sys_prompt},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                f"Source type: {source_type}\n"
                                f"Source reference: {reference}"
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": image_data_url},
                        },
                    ],
                },
            ],
        )
        return parse_evidence_candidates(response_text(response))
