"""Image-modality analysis using LiteLLM and Gemini."""

import base64
import mimetypes
import os
from pathlib import Path

from litellm import completion

from src.llm.common import parse_evidence_candidates, response_text
from src.prompts import get_image_modality_sys_prompt
from src.schemas import EvidenceCandidate

DEFAULT_MODEL = "gemini/gemini-3.8-flash"
ALLOWED_MODELS = (
    "gemini/gemini-3.8-flash",
    "gemini/gemini-3.6-flash",
    "gemini/gemini-3.5-flash-lite",
    "gemini/gemini-3.1-flash-lite",
)
SUPPORTED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/heic",
    "image/heif",
}


class ImageAnalyzer:
    """Describe visible vehicle damage without making a claim decision."""

    def __init__(
        self,
        model: str | None = None,
        sys_prompt: str | None = None,
        api_key: str | None = None,
    ) -> None:
        """Configure the image model and its Gemini API key."""
        self.model = model or os.getenv("IMAGE_MODEL") or DEFAULT_MODEL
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
        self, image_path: str | Path, source_ref: str | None = None
    ) -> list[EvidenceCandidate]:
        """Analyze an image and return validated, source-grounded evidence."""
        path = Path(image_path)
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
        encoded_image = base64.b64encode(image_bytes).decode("ascii")
        image_data_url = f"data:{mime_type};base64,{encoded_image}"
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
                                f"Inspect the vehicle image at source "
                                f"{reference!r}. Describe only visible damage "
                                "and uncertainty; do not infer coverage or "
                                "fraud."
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
