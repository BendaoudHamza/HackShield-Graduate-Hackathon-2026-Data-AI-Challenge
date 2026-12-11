"""Image agent: turns damage photos into structured Evidence via a vision model (or a mock)."""
from __future__ import annotations

import asyncio
import base64
import io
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
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, ValidationError

from vericlaim.agents import damage_model
from vericlaim.models import AgentError, Evidence

load_dotenv()


class VisionResult(BaseModel):
    """Schema the vision model must return."""
    usable: bool
    damaged_area: Literal["front", "rear", "left_side", "right_side", "roof", "unknown"]
    damage_type: Literal["dent", "scratch", "crack", "broken_part", "none", "unknown"]
    severity: Literal["none", "minor", "moderate", "severe", "unknown"]
    description: str
    confidence: float = Field(ge=0, le=1)


IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg"}
MAX_SIDE = 1024  # photos are shrunk to this before sending: cheaper and faster, enough to see damage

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


def _backend() -> Literal["mock", "local", "llm"]:
    """VERICLAIM_MOCK=1 -> mock; VERICLAIM_VISION=local|llm|mock forces one; else the local model if its
    weights and PyTorch are present, else the LLM if a key is set, else mock."""
    if os.getenv("VERICLAIM_MOCK") == "1":
        return "mock"
    forced = os.getenv("VERICLAIM_VISION")
    if forced in ("mock", "local", "llm"):
        return forced  # type: ignore[return-value]
    if damage_model.available():
        return "local"
    return "llm" if os.getenv("LLM_API_KEY") else "mock"


def _ask_local(data: bytes) -> VisionResult:
    """Local classifier: damage type only (VehiDE has no zone or severity labels)."""
    probs = damage_model.predict(Image.open(io.BytesIO(data)))
    top = max(probs, key=probs.get)
    ranked = ", ".join(f"{damage_model.CLASSES[c][0]} {p:.2f}" for c, p in sorted(probs.items(), key=lambda x: -x[1])[:3])
    return VisionResult(usable=True, damaged_area="unknown", damage_type=damage_model.CLASSES[top][1][0],
                        severity="unknown", confidence=probs[top],
                        description=f"Local classifier, top classes: {ranked}.")


def _load_image(path: Path) -> tuple[bytes, str]:
    """Return (image bytes, mime type); raise low_quality if missing, empty or unreadable."""
    if not path.is_file() or path.stat().st_size == 0:
        raise AgentError("low_quality", f"{path.name}: missing or empty file")
    ext = path.suffix.lower()
    try:
        if ext == ".svg":
            return cairosvg.svg2png(url=str(path), output_width=MAX_SIDE), "image/png"
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")  # phone photos carry their rotation in EXIF
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=85)
    except Exception as e:
        raise AgentError("low_quality", f"{path.name}: unreadable ({type(e).__name__})") from e
    return buf.getvalue(), "image/jpeg"


def _strip_fences(text: str) -> str:
    # Some models wrap JSON in ```json fences despite the prompt.
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())


async def _ask_model(data: bytes, mime: str, model: str) -> tuple[VisionResult, dict]:
    """Call the vision model; retry once on invalid JSON/schema. Returns (result, token usage summed over calls)."""
    url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
    messages = [{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": url}},
    ]}]
    last, usage = "", {"prompt_tokens": 0, "completion_tokens": 0}
    for _ in range(2):
        try:
            resp = await litellm.acompletion(model=model, messages=messages, temperature=0,
                                             api_key=os.getenv("LLM_API_KEY"))
        except Exception as e:  # network/auth/provider errors
            raise AgentError("extraction_failed", f"model call failed ({type(e).__name__})") from e
        for k in usage:
            usage[k] += getattr(getattr(resp, "usage", None), k, 0) or 0
        try:
            return VisionResult.model_validate_json(_strip_fences(resp.choices[0].message.content or "")), usage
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
        ("area", f"The damage is on the {r.damaged_area.replace('_', ' ')} of the vehicle."
         if r.damaged_area != "unknown" else "The damaged area could not be determined from the image.",
         {"damaged_area": r.damaged_area}),
        ("damage-type", f"The damage type is {r.damage_type.replace('_', ' ')}.",
         {"damage_type": r.damage_type}),
        ("severity", f"The damage severity is {r.severity}." if r.severity != "unknown"
         else "The damage severity could not be determined from the image.", {"severity": r.severity}),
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
    backend = _backend()
    if backend == "mock":
        area, dtype, sev = MOCK.get(path.stem, ("unknown", "unknown", "none"))
        conf = 0.6 if path.stem in MOCK else 0.3
        result = VisionResult(usable=True, damaged_area=area, damage_type=dtype, severity=sev,
                              description="Mock analysis (no model called).", confidence=conf)
        model, usage = "mock", {}
    elif backend == "local":
        result = await asyncio.to_thread(_ask_local, data)
        model, usage = f"local:{damage_model.WEIGHTS.stem}", {}
    else:
        model = os.getenv("LLM_MODEL") or ""
        if not model:
            raise AgentError("invalid_input", "LLM_MODEL is not set")
        result, usage = await _ask_model(data, mime, model)
        if not result.usable:
            raise AgentError("low_quality", f"{path.name}: model judged the image unusable")
    meta = {"latency_ms": round((time.perf_counter() - start) * 1000), "model": model, **usage}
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
