"""Image agent: turns damage photos into structured Evidence via a vision model (or a mock)."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Literal

import cairosvg
import litellm
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

load_dotenv()


# TODO: import from vericlaim.models
class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict = {}


# TODO: import from vericlaim.models
class AgentError(Exception):
    def __init__(self, code: Literal["low_quality", "extraction_failed", "invalid_input"], detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class VisionResult(BaseModel):
    """Schema the vision model must return."""
    usable: bool
    damaged_area: Literal["front", "rear", "left_side", "right_side", "roof", "unknown"]
    damage_type: Literal["dent", "scratch", "crack", "broken_part", "none", "unknown"]
    severity: Literal["none", "minor", "moderate", "severe"]
    description: str
    confidence: float = Field(ge=0, le=1)


IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg"}
MAGIC = {".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}

PROMPT = """You are a car-insurance damage inspector. Look at the vehicle image and answer with JSON only,
no markdown, no extra text, exactly this shape:
{"usable": bool, "damaged_area": "front|rear|left_side|right_side|roof|unknown",
 "damage_type": "dent|scratch|crack|broken_part|none|unknown",
 "severity": "none|minor|moderate|severe", "description": str, "confidence": float between 0 and 1}
Set "usable" to false if the image is too blurry, dark or does not show a vehicle."""

# Fixed answers for the sample claim files: (area, damage_type, severity).
MOCK = {
    "damage-left-side": ("left_side", "dent", "moderate"),
    "damage-front-bumper": ("front", "crack", "moderate"),
    "damage-rear-view": ("rear", "scratch", "minor"),
}


def _mock_mode() -> bool:
    return not os.getenv("LLM_API_KEY") or os.getenv("VERICLAIM_MOCK") == "1"


def _load_image(path: Path) -> tuple[bytes, str]:
    """Return (image bytes, mime type); raise low_quality if missing, empty or unreadable."""
    if not path.is_file() or path.stat().st_size == 0:
        raise AgentError("low_quality", f"{path.name}: missing or empty file")
    ext = path.suffix.lower()
    try:
        if ext == ".svg":
            return cairosvg.svg2png(url=str(path), output_width=1024), "image/png"
        data = path.read_bytes()
    except Exception as e:
        raise AgentError("low_quality", f"{path.name}: unreadable ({type(e).__name__})") from e
    if not data.startswith(MAGIC[ext]):
        raise AgentError("low_quality", f"{path.name}: not a valid {ext[1:]} file")
    return data, "image/png" if ext == ".png" else "image/jpeg"


def _strip_fences(text: str) -> str:
    # Some models wrap JSON in ```json fences despite the prompt.
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())


async def _ask_model(data: bytes, mime: str, model: str) -> VisionResult:
    """Call the vision model; retry once on invalid JSON/schema."""
    url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
    messages = [{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": url}},
    ]}]
    last = ""
    for _ in range(2):
        try:
            resp = await litellm.acompletion(model=model, messages=messages, temperature=0,
                                             api_key=os.getenv("LLM_API_KEY"))
        except Exception as e:  # network/auth/provider errors
            raise AgentError("extraction_failed", f"model call failed ({type(e).__name__})") from e
        try:
            return VisionResult.model_validate_json(_strip_fences(resp.choices[0].message.content or ""))
        except ValidationError as e:
            last = str(e.errors()[0]["msg"])
    raise AgentError("extraction_failed", f"invalid model output after retry: {last}")


def _slug(stem: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or "file"


def _to_evidence(path: Path, r: VisionResult, meta: dict, mock: bool) -> list[Evidence]:
    """One Evidence per finding, with deterministic IDs."""
    base = f"ev-image-{_slug(path.stem)}"
    extra = {"meta": meta, **({"mock": True} if mock else {})}
    findings = [
        ("area", f"The damage is on the {r.damaged_area.replace('_', ' ')} of the vehicle.",
         {"damaged_area": r.damaged_area}),
        ("damage-type", f"The damage type is {r.damage_type.replace('_', ' ')}.",
         {"damage_type": r.damage_type}),
        ("severity", f"The damage severity is {r.severity}.", {"severity": r.severity}),
    ]
    return [
        Evidence(evidence_id=f"{base}-{suffix}", source_type="image", source_ref=str(path),
                 claim=claim, confidence=r.confidence,
                 attributes={**attrs, "description": r.description, **extra})
        for suffix, claim, attrs in findings
    ]


async def _analyse(path: Path) -> list[Evidence]:
    start = time.perf_counter()
    data, mime = _load_image(path)  # validate the file even in mock mode
    if _mock_mode():
        area, dtype, sev = MOCK.get(path.stem, ("unknown", "unknown", "none"))
        conf = 0.6 if path.stem in MOCK else 0.3
        result = VisionResult(usable=True, damaged_area=area, damage_type=dtype, severity=sev,
                              description="Mock analysis (no model called).", confidence=conf)
        model = "mock"
    else:
        model = os.getenv("LLM_MODEL") or ""
        if not model:
            raise AgentError("invalid_input", "LLM_MODEL is not set")
        result = await _ask_model(data, mime, model)
        if not result.usable:
            raise AgentError("low_quality", f"{path.name}: model judged the image unusable")
    meta = {"latency_ms": round((time.perf_counter() - start) * 1000), "model": model}
    return _to_evidence(path, result, meta, mock=model == "mock")


async def run(claim: dict, files: dict[str, Path]) -> list[Evidence]:
    """Analyse every image attachment; non-image files are ignored, no images -> []."""
    images = [Path(p) for p in files.values() if Path(p).suffix.lower() in IMAGE_EXTS]
    results = await asyncio.gather(*(_analyse(p) for p in images))
    return [ev for evs in results for ev in evs]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m vericlaim.agents.image_agent <path-to-image>")
    img = Path(sys.argv[1])
    try:
        evs = asyncio.run(run({}, {img.name: img}))
    except AgentError as e:
        print(json.dumps({"error": e.code, "detail": e.detail}, indent=2))
        sys.exit(1)
    print(json.dumps([e.model_dump() for e in evs], indent=2))
