"""Cloud-only Groq API client supporting text, JSON mode, vision (qwen3.8-27b),
prompt-guard, and Whisper audio transcription with rate-limit pacing & disk caching."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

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


# HTTP statuses worth retrying (rate limit, transient upstream/server failures)
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
_MAX_ATTEMPTS = 4


class GroqClient:
    """Thin, zero-local-weight client for Groq's OpenAI-compatible REST endpoints.

    One pooled, thread-safe ``httpx.Client`` is reused for every call so parallel specialist
    agents share keep-alive TLS connections instead of opening a new connection per request.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        if self.settings.use_cache:
            self.settings.cache_dir.mkdir(parents=True, exist_ok=True)
        self._http: httpx.Client | None = None
        self._http_lock = threading.Lock()

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.api_key and self.settings.api_key.strip())

    def _client(self) -> httpx.Client:
        if self._http is None:
            with self._http_lock:
                if self._http is None:
                    self._http = httpx.Client(
                        base_url=self.settings.groq_base_url,
                        timeout=httpx.Timeout(45.0, connect=10.0),
                        headers={
                            "Authorization": f"Bearer {self.settings.api_key}",
                            "User-Agent": "VeriClaim/0.1",
                        },
                        limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
                    )
        return self._http

    def close(self) -> None:
        if self._http is not None:
            self._http.close()
            self._http = None

    def _cache_path(self, key_payload: dict[str, Any]) -> Path:
        digest = hashlib.sha256(
            json.dumps(key_payload, sort_keys=True, ensure_ascii=True).encode("utf-8")
        ).hexdigest()
        return self.settings.cache_dir / f"{digest}.json"

    @staticmethod
    def _write_cache_atomic(cache_file: Path, payload: dict[str, Any]) -> None:
        """Write-then-rename so concurrent threads never read a half-written cache entry."""
        tmp = cache_file.with_suffix(f".{uuid.uuid4().hex}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cache_file)

    def chat_completion(
        self,
        *,
        stage: str,
        model: str,
        messages: list[dict[str, Any]] | None = None,
        json_mode: bool = True,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        use_cache: bool | None = None,
        cache_key_messages: Any = None,
        build_messages: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> tuple[str, CallTelemetry]:
        """Call /chat/completions with disk caching and bounded retries.

        ``cache_key_messages`` lets callers key the cache on a cheap fingerprint (e.g. an image
        hash) and ``build_messages`` defers expensive payload construction (image re-encoding)
        until a real network call is needed.
        """
        should_cache = self.settings.use_cache if use_cache is None else use_cache
        cache_key = {
            "v": "1",
            "model": model,
            "messages": cache_key_messages if cache_key_messages is not None else messages,
            "json_mode": json_mode,
            "temperature": temperature,
        }
        cache_file = self._cache_path(cache_key)
        t_start = time.perf_counter()

        if should_cache and cache_file.exists():
            try:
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
            except (json.JSONDecodeError, KeyError, OSError):
                pass  # Corrupt cache entry: fall through to a fresh call

        if not self.is_configured:
            raise GroqCloudError("GROQ_API_KEY is not configured in environment/.env")

        if messages is None:
            if build_messages is None:
                raise ValueError("chat_completion requires messages or build_messages")
            messages = build_messages()

        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        http = self._client()
        last_err: str = "no attempt made"
        for attempt in range(_MAX_ATTEMPTS):
            t_req = time.perf_counter()
            try:
                resp = http.post("/chat/completions", json=body)
            except httpx.HTTPError as exc:  # network / timeout: transient, retry with backoff
                last_err = f"{type(exc).__name__}: {exc}"
                time.sleep(0.75 * (attempt + 1))
                continue

            if resp.status_code in _RETRYABLE_STATUS:
                last_err = f"HTTP {resp.status_code}"
                try:
                    retry_after = float(resp.headers.get("retry-after", ""))
                except ValueError:
                    retry_after = 1.5 * (attempt + 1)
                time.sleep(min(retry_after, 12.0))
                continue
            if resp.status_code >= 400:
                if json_mode and "response_format" in body and resp.status_code == 400:
                    # Some models reject json_object mode: retry once without it
                    body.pop("response_format", None)
                    last_err = "HTTP 400 with response_format"
                    continue
                # Auth/permission/validation errors will not fix themselves: fail fast
                raise GroqCloudError(
                    f"Groq API rejected stage={stage} model={model}: "
                    f"HTTP {resp.status_code} {resp.text[:200]}"
                )

            try:
                payload = resp.json()
                content = payload["choices"][0]["message"]["content"] or ""
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                last_err = f"malformed response: {exc}"
                continue
            api_ms = round((time.perf_counter() - t_req) * 1000.0, 2)
            usage = payload.get("usage") or {}
            p_tok = int(usage.get("prompt_tokens", 0))
            c_tok = int(usage.get("completion_tokens", 0))

            if should_cache:
                self._write_cache_atomic(
                    cache_file,
                    {
                        "content": content,
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "api_latency_ms": api_ms,
                    },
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

        raise GroqCloudError(
            f"Groq API call failed after {_MAX_ATTEMPTS} attempts for stage={stage} model={model}: {last_err}"
        )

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

    def prompt_injection_score(self, *, stage: str, text: str) -> tuple[float, CallTelemetry]:
        """Score ``text`` with the Prompt Guard classifier: 0 = benign, 1 = injection/jailbreak.

        The classifier replies with a bare probability (e.g. ``0.9993``); a label reply
        (``BENIGN`` / ``MALICIOUS`` / ``JAILBREAK``) is also accepted. Raises ValueError if the
        reply is neither, so callers can fall back to pattern matching.
        """
        raw, tel = self.chat_completion(
            stage=stage,
            model=self.settings.prompt_guard_model,
            messages=[{"role": "user", "content": text}],
            json_mode=False,
            temperature=0.0,
            max_tokens=16,
        )
        reply = raw.strip()
        num = re.search(r"\d*\.?\d+(?:[eE]-?\d+)?", reply)
        if num:
            score = float(num.group(0))
            if 0.0 <= score <= 1.0:
                return score, tel
        upper = reply.upper()
        if any(label in upper for label in ("MALICIOUS", "JAILBREAK", "INJECTION", "UNSAFE")):
            return 1.0, tel
        if any(label in upper for label in ("BENIGN", "SAFE")):
            return 0.0, tel
        raise ValueError(f"Unrecognised prompt-guard reply: {reply[:60]!r}")

    def vision_json(
        self,
        *,
        stage: str,
        image_bytes: bytes,
        prompt: str,
        max_tokens: int = 600,
        use_cache: bool | None = None,
    ) -> tuple[dict[str, Any], CallTelemetry]:
        image_digest = hashlib.sha256(image_bytes).hexdigest()

        def _build() -> list[dict[str, Any]]:
            return [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": prepare_image_data_url(image_bytes)}},
                    ],
                }
            ]

        raw, tel = self.chat_completion(
            stage=stage,
            model=self.settings.vision_model,
            build_messages=_build,
            # Key the cache on the image hash, not a multi-hundred-KB base64 string
            cache_key_messages={"prompt": prompt, "image_sha256": image_digest},
            json_mode=False,  # qwen3.8-27b multimodal works cleanly with JSON prompt extraction
            temperature=0.0,
            max_tokens=max_tokens,
            use_cache=use_cache,
        )
        return extract_json_object(raw), tel

    def transcribe_audio(self, audio_path: Path) -> tuple[str, CallTelemetry]:
        """Transcribe a voice statement with Whisper, using the same disk cache and retry policy
        as chat calls. The cache is keyed on the audio file's SHA-256, so re-checking the same
        claim never re-uploads the recording."""
        t_start = time.perf_counter()
        model = self.settings.audio_model
        try:
            audio_bytes = audio_path.read_bytes()
        except OSError as exc:
            raise GroqCloudError(f"Audio file unreadable: {audio_path.name}: {exc}") from exc

        cache_file = self._cache_path(
            {"v": "1", "kind": "audio", "model": model, "sha256": hashlib.sha256(audio_bytes).hexdigest()}
        )
        if self.settings.use_cache and cache_file.exists():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                return str(cached["text"]), CallTelemetry(
                    stage="audio_transcription",
                    model=model,
                    latency_ms=ms,
                    api_latency_ms=float(cached.get("api_latency_ms", ms)),
                    cached=True,
                )
            except (json.JSONDecodeError, KeyError, OSError):
                pass  # corrupt cache entry: transcribe again

        if not self.is_configured:
            raise GroqCloudError("GROQ_API_KEY is not configured for audio transcription")

        http = self._client()
        last_err = "no attempt made"
        for attempt in range(_MAX_ATTEMPTS):
            t_req = time.perf_counter()
            try:
                resp = http.post(
                    "/audio/transcriptions",
                    data={"model": model, "response_format": "json"},
                    files={"file": (audio_path.name, audio_bytes, "application/octet-stream")},
                )
            except httpx.HTTPError as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                time.sleep(0.75 * (attempt + 1))
                continue
            if resp.status_code in _RETRYABLE_STATUS:
                last_err = f"HTTP {resp.status_code}"
                try:
                    retry_after = float(resp.headers.get("retry-after", ""))
                except ValueError:
                    retry_after = 1.5 * (attempt + 1)
                time.sleep(min(retry_after, 12.0))
                continue
            if resp.status_code >= 400:
                raise GroqCloudError(
                    f"Audio transcription rejected for {audio_path.name}: HTTP {resp.status_code} {resp.text[:200]}"
                )
            try:
                text = str(resp.json().get("text", "")).strip()
            except ValueError as exc:
                last_err = f"malformed response: {exc}"
                continue
            api_ms = round((time.perf_counter() - t_req) * 1000.0, 2)
            if self.settings.use_cache:
                self._write_cache_atomic(cache_file, {"text": text, "api_latency_ms": api_ms})
            return text, CallTelemetry(
                stage="audio_transcription",
                model=model,
                latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                api_latency_ms=api_ms,
            )
        raise GroqCloudError(
            f"Audio transcription failed after {_MAX_ATTEMPTS} attempts for {audio_path.name}: {last_err}"
        )
