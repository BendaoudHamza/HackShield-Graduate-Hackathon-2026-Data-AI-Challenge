"""Cloud-only Groq API client supporting text, JSON mode, vision (qwen3.8-27b),
prompt-guard, and Whisper audio transcription with rate-limit pacing & disk caching."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from vericlaim.config import Settings, estimate_cost_usd, get_settings
from vericlaim.models.schemas import CallTelemetry


class GroqCloudError(RuntimeError):
    """Raised when the Groq Cloud API fails after retries or has no API key."""


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Robustly parse JSON object from LLM output, stripping <think> tags or fences."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    # Fallback: locate outermost {...}
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"Could not extract JSON object from model response: {raw_text[:200]!r}")


def prepare_image_data_url(image_bytes: bytes, max_side: int = 960) -> str:
    """Validate and downscale raster image bytes in-memory via Pillow to optimize cloud vision latency."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = img.convert("RGB")
        w, h = img.size
        if max(w, h) > max_side:
            scale = max_side / float(max(w, h))
            img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"


class GroqClient:
    """Thin, zero-local-weight client for Groq's OpenAI-compatible REST endpoints."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        if self.settings.use_cache:
            self.settings.cache_dir.mkdir(parents=True, exist_ok=True)

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.api_key and self.settings.api_key.strip())

    def _cache_path(self, key_payload: dict[str, Any]) -> Path:
        digest = hashlib.sha256(
            json.dumps(key_payload, sort_keys=True, ensure_ascii=True).encode("utf-8")
        ).hexdigest()
        return self.settings.cache_dir / f"{digest}.json"

    def chat_completion(
        self,
        *,
        stage: str,
        model: str,
        messages: list[dict[str, Any]],
        json_mode: bool = True,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        use_cache: bool | None = None,
    ) -> tuple[str, CallTelemetry]:
        should_cache = self.settings.use_cache if use_cache is None else use_cache
        cache_key = {
            "v": "1",
            "model": model,
            "messages": messages,
            "json_mode": json_mode,
            "temperature": temperature,
        }
        cache_file = self._cache_path(cache_key)
        t_start = time.perf_counter()

        if should_cache and cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            p_tok = int(cached.get("prompt_tokens", 0))
            c_tok = int(cached.get("completion_tokens", 0))
            tel = CallTelemetry(
                stage=stage,
                model=model,
                latency_ms=elapsed_ms,
                api_latency_ms=float(cached.get("api_latency_ms", elapsed_ms)),
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                estimated_cost_usd=estimate_cost_usd(model, p_tok, c_tok),
                cached=True,
            )
            return str(cached["content"]), tel

        if not self.is_configured:
            raise GroqCloudError("GROQ_API_KEY is not configured in environment/.env")

        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.settings.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "VeriClaim/0.1",
        }

        last_err: Exception | None = None
        for attempt in range(4):
            t_req = time.perf_counter()
            try:
                with httpx.Client(timeout=35.0) as client:
                    resp = client.post(
                        f"{self.settings.groq_base_url}/chat/completions",
                        headers=headers,
                        json=body,
                    )
                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("retry-after", 2.5 * (attempt + 1)))
                    time.sleep(min(retry_after, 12.0))
                    continue
                if resp.status_code >= 500:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if resp.status_code >= 400 and json_mode and "response_format" in body:
                    # Retry once without response_format if a specific model rejects json_object mode
                    body.pop("response_format", None)
                    continue
                resp.raise_for_status()
                payload = resp.json()
                api_ms = round((time.perf_counter() - t_req) * 1000.0, 2)
                content = payload["choices"][0]["message"]["content"] or ""
                usage = payload.get("usage") or {}
                p_tok = int(usage.get("prompt_tokens", 0))
                c_tok = int(usage.get("completion_tokens", 0))

                if should_cache:
                    cache_file.write_text(
                        json.dumps(
                            {
                                "content": content,
                                "prompt_tokens": p_tok,
                                "completion_tokens": c_tok,
                                "api_latency_ms": api_ms,
                            },
                            ensure_ascii=False,
                        ),
                        encoding="utf-8",
                    )

                total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                tel = CallTelemetry(
                    stage=stage,
                    model=model,
                    latency_ms=total_ms,
                    api_latency_ms=api_ms,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    estimated_cost_usd=estimate_cost_usd(model, p_tok, c_tok),
                    cached=False,
                )
                return content, tel
            except Exception as exc:
                last_err = exc
                time.sleep(1.0 * (attempt + 1))

        raise GroqCloudError(f"Groq API call failed for stage={stage} model={model}: {last_err}")

    def chat_json(
        self,
        *,
        stage: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1024,
        use_cache: bool | None = None,
    ) -> tuple[dict[str, Any], CallTelemetry]:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        raw, tel = self.chat_completion(
            stage=stage,
            model=model,
            messages=messages,
            json_mode=True,
            temperature=0.0,
            max_tokens=max_tokens,
            use_cache=use_cache,
        )
        return extract_json_object(raw), tel

    def vision_json(
        self,
        *,
        stage: str,
        image_bytes: bytes,
        prompt: str,
        max_tokens: int = 600,
        use_cache: bool | None = None,
    ) -> tuple[dict[str, Any], CallTelemetry]:
        data_url = prepare_image_data_url(image_bytes)
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            }
        ]
        raw, tel = self.chat_completion(
            stage=stage,
            model=self.settings.vision_model,
            messages=messages,
            json_mode=False,  # qwen3.8-27b multimodal works cleanly with JSON prompt extraction
            temperature=0.0,
            max_tokens=max_tokens,
            use_cache=use_cache,
        )
        return extract_json_object(raw), tel

    def transcribe_audio(self, audio_path: Path) -> tuple[str, CallTelemetry]:
        if not self.is_configured:
            raise GroqCloudError("GROQ_API_KEY is not configured for audio transcription")
        t0 = time.perf_counter()
        headers = {"Authorization": f"Bearer {self.settings.api_key}"}
        with open(audio_path, "rb") as fp:
            files = {"file": (audio_path.name, fp, "application/octet-stream")}
            data = {"model": self.settings.audio_model, "response_format": "json"}
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(
                    f"{self.settings.groq_base_url}/audio/transcriptions",
                    headers=headers,
                    data=data,
                    files=files,
                )
                resp.raise_for_status()
                text = resp.json().get("text", "").strip()
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return text, CallTelemetry(
            stage="audio_transcription",
            model=self.settings.audio_model,
            latency_ms=ms,
            api_latency_ms=ms,
        )
