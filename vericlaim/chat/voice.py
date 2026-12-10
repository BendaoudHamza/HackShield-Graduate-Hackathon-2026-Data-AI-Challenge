"""Speech to text, on this machine only: faster-whisper ("small" on CPU, "medium" on a GPU).

Optional dependency (requirements-voice.txt). The model downloads once to the local Hugging Face
cache on first use; it is never committed and audio never leaves the machine. Everything else in
the app works without it: `available()` is False, the UI hides every voice control, and the audio
agent records that a voice statement could not be transcribed.

Device and model are chosen automatically: with a CUDA GPU visible to CTranslate2 and no
VERICLAIM_WHISPER_DEVICE set, "medium" on cuda float16; otherwise "small" on CPU int8. Settings
override this: VERICLAIM_WHISPER_DEVICE ("cpu" / "cuda"), VERICLAIM_WHISPER_MODEL,
VERICLAIM_WHISPER_COMPUTE, and VERICLAIM_VOICE=off switches voice off entirely
(CUDA_VISIBLE_DEVICES= or -1 keeps everything on CPU). On Windows the CUDA 12 / cuDNN 9 DLLs
are taken from PyTorch's lib folder or pip nvidia-* wheels when present; without them it stays on CPU.

Decoding: language detected first when not given, then beam search 5 at temperature 0 with a short
claim-domain initial prompt in that language (it helps with spelled-out amounts such as "mille deux
cents euros") and word timestamps, so each word carries its own probability (the audio agent only
compares an amount or a date whose words are all clear enough). One lazily loaded model per
process, shared by the chat and the audio agent; calls are serialised (thread-safe) and results are
cached by file content, language and model.
"""

import functools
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
DEFAULT_MODEL = "small"  # CPU default (shipped); "medium" when a GPU is used
GPU_MODEL = "medium"
SAMPLE_RATE = 16_000
TEMPERATURE = 0.0
# Short context in the speaker's language: what kind of statement this is and how amounts and
# dates are said. Not a script: the model still writes only what it hears.
INITIAL_PROMPTS = {
    "fr": (
        "Déclaration de sinistre automobile. Montants en euros, par exemple mille deux cents euros. "
        "Dates comme hier, le 14 octobre."
    ),
    "en": (
        "Car insurance claim statement. Amounts in euros, for example one thousand two hundred euros. "
        "Dates like yesterday, the 14th of October."
    ),
}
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


def _cuda_dll_dirs() -> list[Path]:
    """Folders that may hold the CUDA 12 / cuDNN 9 DLLs on Windows (PyTorch's lib, pip nvidia-* wheels)."""
    dirs: list[Path] = []
    for package in ("torch", "nvidia"):
        spec = importlib.util.find_spec(package)
        for root in (spec.submodule_search_locations or []) if spec else []:
            root = Path(root)
            dirs += [root / "lib"] if package == "torch" else sorted(root.glob("*/bin"))
    return [d for d in dirs if d.is_dir()]


@functools.cache
def cuda_available() -> bool:
    """A CUDA device CTranslate2 can really use.

    False when CUDA_VISIBLE_DEVICES is set empty or to -1, when no device is visible, or (Windows)
    when cuBLAS 12 / cuDNN 9 cannot be loaded: then the app stays on CPU instead of failing later.
    """
    if os.environ.get("CUDA_VISIBLE_DEVICES", "unset").strip() in ("", "-1"):
        return False
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() < 1:
            return False
        if os.name == "nt":
            import ctypes

            for folder in _cuda_dll_dirs():
                os.add_dll_directory(str(folder))
            for dll in ("cublas64_12.dll", "cudnn64_9.dll"):
                ctypes.WinDLL(dll)
        return True
    except Exception:  # not installed, no driver, CUDA libraries missing
        return False


def device() -> str:
    """VERICLAIM_WHISPER_DEVICE, else "cuda" when a GPU is visible, else "cpu"."""
    return os.environ.get(DEVICE_ENV, "").strip().lower() or ("cuda" if cuda_available() else "cpu")


def model_name() -> str:
    """VERICLAIM_WHISPER_MODEL, else "medium" on a GPU and "small" on CPU."""
    return os.environ.get(MODEL_ENV, "").strip() or (GPU_MODEL if device() == "cuda" else DEFAULT_MODEL)


def compute_type() -> str:
    """VERICLAIM_WHISPER_COMPUTE, else float16 on a GPU and int8 on CPU."""
    return os.environ.get(COMPUTE_ENV, "").strip() or ("float16" if device() == "cuda" else "int8")


def settings() -> dict[str, str]:
    """Model, device and precision in use (or that would be used), for /api/capabilities."""
    return {"model": model_name(), "device": device(), "compute_type": compute_type()}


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
        cuda_available.cache_clear()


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
        from faster_whisper.audio import decode_audio

        audio = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
        duration = len(audio) / SAMPLE_RATE
        if duration > MAX_SECONDS + 0.5:
            raise AudioRejected(f"{path.name} lasts {duration:.0f} s; the limit is {MAX_SECONDS} s.")
        if language is None:  # detect first, so the initial prompt is in the speaker's language
            language, _, _ = model.detect_language(audio)
        segments, info = model.transcribe(
            audio,
            language=language,
            beam_size=BEAM_SIZE,
            temperature=TEMPERATURE,
            initial_prompt=INITIAL_PROMPTS.get(language),
            word_timestamps=True,
            vad_filter=False,
        )
        segs = [
            {
                "start": round(float(s.start), 2),
                "end": round(float(s.end), 2),
                "text": s.text.strip(),
                "avg_logprob": round(float(s.avg_logprob), 3),
                "no_speech_prob": round(float(s.no_speech_prob), 3),
                "words": [
                    {
                        "word": w.word.strip(),
                        "start": round(float(w.start), 2),
                        "end": round(float(w.end), 2),
                        "probability": round(float(w.probability), 3),
                    }
                    for w in (s.words or [])
                ],
            }
            for s in segments
        ]
        result = {
            "text": " ".join(s["text"] for s in segs).strip(),
            "language": info.language,
            "duration_s": round(float(info.duration), 2),
            "segments": segs,
            "transcribe_s": round(time.perf_counter() - started, 2),
            "method": method(),
            "device": device(),
        }
        _cache[key] = result
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
        return dict(result)
