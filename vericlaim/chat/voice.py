"""Speech to text, on this machine only: faster-whisper ("small", CPU, int8 by default).

Optional dependency (requirements-voice.txt). The model downloads once to the local Hugging Face
cache on first use; it is never committed and audio never leaves the machine. Everything else in
the app works without it: `available()` is False, the UI hides every voice control, and the audio
agent records that a voice statement could not be transcribed.

Settings: VERICLAIM_WHISPER_MODEL (default "small"), VERICLAIM_WHISPER_DEVICE ("cpu" by default,
"cuda" optional), VERICLAIM_WHISPER_COMPUTE (default "int8"), VERICLAIM_VOICE=off to switch voice
off entirely. One lazily loaded model per process, shared by the chat and the audio agent; calls
are serialised (thread-safe) and results are cached by file content.
"""

import hashlib
import importlib.util
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

MODEL_ENV = "VERICLAIM_WHISPER_MODEL"
DEVICE_ENV = "VERICLAIM_WHISPER_DEVICE"
COMPUTE_ENV = "VERICLAIM_WHISPER_COMPUTE"
VOICE_ENV = "VERICLAIM_VOICE"
DEFAULT_MODEL = "small"
MAX_SECONDS = 60
MAX_BYTES = 10 * 1024 * 1024
BEAM_SIZE = 5
CACHE_SIZE = 64
# Accepted recordings and their file signatures: webm (EBML), ogg, wav (RIFF....WAVE), mp4 / m4a (ftyp).
AUDIO_EXT = (".webm", ".ogg", ".wav", ".mp4", ".m4a")


class VoiceUnavailable(RuntimeError):
    """faster-whisper or its model cannot be used on this machine."""


class AudioRejected(ValueError):
    """The recording is not accepted (type, size or length)."""


_model: Any = None
_failed: str | None = None
_lock = threading.Lock()
_cache: "OrderedDict[tuple[str, str | None, str], dict[str, Any]]" = OrderedDict()
_stats: dict[str, float] = {}


def model_name() -> str:
    return os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL


def device() -> str:
    return os.environ.get(DEVICE_ENV, "").strip().lower() or "cpu"


def compute_type() -> str:
    return os.environ.get(COMPUTE_ENV, "").strip() or "int8"


def method() -> str:
    """Name written into evidences and transcripts."""
    return f"faster_whisper_{model_name()}"


def available() -> bool:
    """True if voice can be used: not switched off, package installed, model not known to fail."""
    if os.environ.get(VOICE_ENV, "").strip().lower() in {"off", "0", "false", "no"}:
        return False
    if _failed is not None:
        return False
    return importlib.util.find_spec("faster_whisper") is not None


def audio_type_error(name: str, data: bytes) -> str | None:
    """Why a recording is refused (extension, signature, size), or None if it is accepted."""
    ext = Path(name).suffix.lower()
    if ext not in AUDIO_EXT:
        return f"{name}: a voice recording must be WEBM, OGG, WAV or M4A."
    if not data:
        return f"{name} is empty."
    if len(data) > MAX_BYTES:
        return f"{name} is larger than 10 MB."
    ok = {
        ".webm": data.startswith(b"\x1a\x45\xdf\xa3"),
        ".ogg": data.startswith(b"OggS"),
        ".wav": data.startswith(b"RIFF") and data[8:12] == b"WAVE",
        ".mp4": data[4:8] == b"ftyp",
        ".m4a": data[4:8] == b"ftyp",
    }[ext]
    return None if ok else f"{name} is not a valid {ext[1:].upper()} recording."


def _get_model() -> Any:
    global _model, _failed
    if _model is not None:
        return _model
    if not available():
        raise VoiceUnavailable(
            _failed or "faster-whisper is not installed (pip install -r requirements-voice.txt)"
        )
    try:
        from faster_whisper import WhisperModel

        started = time.perf_counter()
        _model = WhisperModel(model_name(), device=device(), compute_type=compute_type())
        _stats["model_load_s"] = round(time.perf_counter() - started, 2)
    except Exception as exc:  # missing model files, no network on first use, bad device...
        _failed = f"{type(exc).__name__}: {exc}"
        raise VoiceUnavailable(_failed) from exc
    return _model


def reset() -> None:
    """Forget the loaded model, the cache and any load failure (the metrics script switches models)."""
    global _model, _failed
    with _lock:
        _model, _failed = None, None
        _cache.clear()
        _stats.clear()


def stats() -> dict[str, float]:
    """Model load time of this process (seconds), for traces and the metrics script."""
    return dict(_stats)


def transcribe(audio_path: str | Path, lang: str | None = None, use_cache: bool = True) -> dict[str, Any]:
    """Transcribe one recording of at most 60 s and 10 MB.

    Returns {text, language, duration_s, segments[{start, end, text, avg_logprob, no_speech_prob}],
    transcribe_s, method}. `lang` is "fr" or "en", or None to let the model detect it. Raises
    AudioRejected (too big, too long) or VoiceUnavailable.
    """
    path = Path(audio_path)
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise AudioRejected(f"{path.name} is larger than 10 MB.")
    language = lang if lang in ("fr", "en") else None
    key = (hashlib.sha256(data).hexdigest(), language, model_name())
    with _lock:
        if use_cache and key in _cache:
            _cache.move_to_end(key)
            return dict(_cache[key])
        model = _get_model()
        started = time.perf_counter()
        segments, info = model.transcribe(str(path), language=language, beam_size=BEAM_SIZE, vad_filter=False)
        if info.duration > MAX_SECONDS + 0.5:  # checked before decoding: segments are produced lazily
            raise AudioRejected(f"{path.name} lasts {info.duration:.0f} s; the limit is {MAX_SECONDS} s.")
        segs = [
            {
                "start": round(s.start, 2),
                "end": round(s.end, 2),
                "text": s.text.strip(),
                "avg_logprob": round(s.avg_logprob, 3),
                "no_speech_prob": round(s.no_speech_prob, 3),
            }
            for s in segments
        ]
        result = {
            "text": " ".join(s["text"] for s in segs).strip(),
            "language": info.language,
            "duration_s": round(info.duration, 2),
            "segments": segs,
            "transcribe_s": round(time.perf_counter() - started, 2),
            "method": method(),
        }
        _cache[key] = result
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
        return dict(result)
