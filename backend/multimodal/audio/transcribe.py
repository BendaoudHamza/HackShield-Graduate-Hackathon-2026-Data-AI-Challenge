"""Timestamped transcription of a voice declaration (OpenAI audio API).

The model comes from OPENAI_MODEL_AUDIO (alias: OPENAI_TRANSCRIPTION_MODEL, see llm.audio_model), never hard-coded. Segment
timestamps are requested first (`verbose_json`); a model that refuses this
format is called again in plain `json`, and the transcript is then marked as
having no timestamps. Nothing else is inferred from the voice: no emotion,
stress, tone or truthfulness, by design.
"""

from __future__ import annotations

import hashlib
import json
import math
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path

from backend.multimodal.common.env import getenv
from backend.multimodal.common import llm
from backend.multimodal.common.llm import LLMUnavailable
from backend.multimodal.contracts import Usage

# OpenAI returns a language name in verbose_json; contract wants BCP 47
_LANG = {"french": "fr", "english": "en", "arabic": "ar", "spanish": "es", "german": "de", "italian": "it", "dutch": "nl"}


@dataclass
class Segment:
    start_s: float
    end_s: float
    text: str
    avg_logprob: float | None = None

    @property
    def confidence(self) -> float | None:
        """exp(mean token log-probability): a technical score, not a judgement on the speaker."""
        return None if self.avg_logprob is None else round(min(1.0, max(0.0, math.exp(self.avg_logprob))), 3)


@dataclass
class Transcript:
    text: str
    model: str
    language_code: str | None = None
    duration_s: float | None = None
    segments: list[Segment] = field(default_factory=list)
    timestamps: bool = False

    @property
    def confidence(self) -> float | None:
        scores = [s.confidence for s in self.segments if s.confidence is not None]
        return round(sum(scores) / len(scores), 3) if scores else None


def wav_duration_s(path: Path) -> float | None:
    """Exact duration for WAV (stdlib); None for compressed formats (not guessed)."""
    try:
        with wave.open(str(path), "rb") as w:
            return round(w.getnframes() / float(w.getframerate()), 2)
    except (wave.Error, EOFError, OSError):
        return None


CACHE_DIR = Path(getenv("MM_AUDIO_CACHE_DIR", str(Path(__file__).resolve().parents[3] / ".cache" / "multimodal-audio")))


def _cache_path(data: bytes, model: str) -> Path:
    return CACHE_DIR / f"{hashlib.sha256(data + model.encode()).hexdigest()}.json"


def audio_configured() -> bool:
    """Same rule as the other agents (key + OPENAI_MODEL_AUDIO, and the global AI switch when the core defines it)."""
    return llm.llm_configured("AUDIO")


def _language(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw:
        return None
    raw = raw.strip().lower()
    return _LANG.get(raw, raw if len(raw) <= 3 else None)


def transcribe(path: Path, filename: str, usage: Usage) -> Transcript:
    model = llm.audio_model()
    if not audio_configured() or not model:
        raise LLMUnavailable("Transcription non configurée ou IA désactivée (OPENAI_MODEL_AUDIO ou OPENAI_TRANSCRIPTION_MODEL).")
    try:
        from openai import APIConnectionError, APITimeoutError, BadRequestError, OpenAI, RateLimitError
    except ImportError as exc:  # pragma: no cover
        raise LLMUnavailable("SDK openai non installé.") from exc

    data = path.read_bytes()
    usage.model = model
    duration = wav_duration_s(path)
    # same audio + same model -> same transcript, no new paid call (reproducible demo)
    cache = _cache_path(data, model)
    use_cache = getenv("MM_AUDIO_CACHE", "1") == "1"
    if use_cache and cache.exists():
        d = json.loads(cache.read_text(encoding="utf-8"))
        usage.engines_tried.append(f"openai:audio:{model}(cache)")
        d["segments"] = [Segment(**x) for x in d["segments"]]
        return Transcript(**d)
    client = OpenAI(api_key=getenv("OPENAI_API_KEY"), timeout=float(getenv("MM_AUDIO_TIMEOUT_S", "90")), max_retries=1)

    def call(**options: object):
        usage.llm_calls += 1
        return client.audio.transcriptions.create(model=model, file=(filename, data), **options)

    try:
        try:
            resp = call(response_format="verbose_json", timestamp_granularities=["segment"])
            usage.engines_tried.append(f"openai:audio:{model}(segments)")
            segments = [
                Segment(float(s.start), float(s.end), str(s.text).strip(), getattr(s, "avg_logprob", None))
                for s in (getattr(resp, "segments", None) or [])
            ]
            text = str(resp.text).strip()
            lang = _language(getattr(resp, "language", None))
            duration = duration or (float(resp.duration) if getattr(resp, "duration", None) else None)
            timestamps = bool(segments)
        except BadRequestError:
            # this model does not offer segment timestamps: plain transcript, said so explicitly
            resp = call(response_format="json")
            usage.engines_tried.append(f"openai:audio:{model}(sans horodatage)")
            text, lang, segments, timestamps = str(resp.text).strip(), None, [], False
    except APITimeoutError as exc:
        raise LLMUnavailable("Délai dépassé pendant la transcription.", retryable=True, code="timeout") from exc
    except (APIConnectionError, RateLimitError) as exc:
        raise LLMUnavailable("Service de transcription indisponible.", retryable=True) from exc
    except Exception as exc:  # APIStatusError and the like: never leak the provider message
        raise LLMUnavailable(f"Transcription impossible ({type(exc).__name__}).") from exc

    price = getenv("MM_PRICE_AUDIO_PER_MIN")
    usage.cost_usd = round(duration / 60 * float(price), 6) if price and duration else None
    result = Transcript(text=text, model=model, language_code=lang, duration_s=duration, segments=segments, timestamps=timestamps)
    if use_cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(asdict(result), ensure_ascii=False), encoding="utf-8")
    return result
