"""The audio agent: the customer's voice statement, turned into text with Qwen3-ASR (Qwen/Qwen3-ASR-0.6B-hf, through
transformers; Apache-2.0).

The portal records the statement in the browser and sends it as a 16 kHz mono WAV file (the browser decodes its own
recording), so the backend only reads WAV with the standard library: no audio package to install. The model finds the
language by itself; French, English and Arabic are the languages the portal expects. Moroccan Arabic (Darija) is not
in the model's list: a statement in another language is kept, with a record that says a person should listen to it.

One record per statement, `ev-audio-transcript`: the text, the language, the length. It is evidence like the others:
the side reader and the consistency rules read it with the written description.
"""

from __future__ import annotations

import contextlib
import io
import logging
import time
import wave
from dataclasses import dataclass
from typing import Protocol

import httpx
import numpy as np
from sqlalchemy.orm import Session

from vericlaim.agents.statement_reader import StatementReader, statement_records
from vericlaim.config import Settings
from vericlaim.db import AttachmentFileRow, ClaimRow
from vericlaim.documents import ExtractionError
from vericlaim.evidence import Evidence
from vericlaim.evidence_store import save_agent_result
from vericlaim.triage import VOICE_SLOT, slot_of

AUDIO_AGENT = "audio_agent"
SAMPLE_RATE = 16_000  # what the model expects
EXPECTED_LANGUAGES = {"French", "English", "Arabic"}
# Words the model should expect (Qwen3-ASR's "context"): the vocabulary of a car claim, in French and English.
CONTEXT = ("Déclaration de sinistre automobile. Car insurance claim. Mots possibles : constat amiable, pare-chocs, "
           "portière, aile, capot, rétroviseur, phare, feu arrière, pare-brise, carrosserie, franchise, devis, "
           "garage, assureur, immatriculation, accrochage, collision, vol, bris de glace, panne.")
CONFIDENCE = 0.8  # the model gives no score; a transcript is good but can mishear a word
GPU_NEEDED_BYTES = 2_500_000_000  # the 0.6B model in bfloat16 (1.7 GB measured) and room to work
log = logging.getLogger(__name__)


class AudioError(ValueError):
    """The file is not a statement the agent can read (not WAV, empty, too long)."""


@dataclass
class Transcript:
    text: str
    language: str | None  # the language the model heard ("French"), None when it could not tell
    seconds: float  # the length of the recording


def read_wav(data: bytes, max_seconds: float) -> tuple[np.ndarray, float]:
    """A WAV file as 16 kHz mono float samples in [-1, 1], and its length in seconds. Stereo is mixed down; another
    sample rate is resampled (linear: enough for speech).
    """
    try:
        with wave.open(io.BytesIO(data)) as w:
            channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise AudioError(f"not a WAV file the agent can read ({exc})") from exc
    if width not in (1, 2, 3, 4) or rate <= 0 or not raw:
        raise AudioError("empty recording, or a sample format the agent does not read")
    seconds = frames / rate
    if seconds > max_seconds:
        raise AudioError(f"the recording is {seconds:.0f} s long; at most {max_seconds:.0f} s are transcribed")
    if width == 1:
        samples = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif width == 3:  # 24-bit: three little-endian bytes per sample, sign-extended through the top byte
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        samples = (((b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16) << 8) >> 8).astype(np.float32) / 8388608.0
    else:
        kind, scale = (np.int16, 32768.0) if width == 2 else (np.int32, 2147483648.0)
        samples = np.frombuffer(raw, kind).astype(np.float32) / scale
    samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE:
        count = max(1, round(len(samples) * SAMPLE_RATE / rate))
        samples = np.interp(np.linspace(0, len(samples) - 1, count), np.arange(len(samples)), samples)
    return samples.astype(np.float32), round(seconds, 2)


class Transcriber(Protocol):
    name: str

    def transcribe(self, samples: np.ndarray) -> tuple[str, str | None]:
        """The text heard, and the language (None when the model could not tell)."""
        ...


def free_ollama(ollama_url: str) -> list[str]:
    """Ask Ollama to take its loaded models out of the graphics card (the document reader and the side reader share
    it; the next call loads them again in a few seconds). Returns the models it unloaded. Errors are ignored.
    """
    unloaded: list[str] = []
    with contextlib.suppress(httpx.HTTPError, ValueError, KeyError):
        for model in httpx.get(f"{ollama_url}/api/ps", timeout=5).json().get("models", []):
            httpx.post(f"{ollama_url}/api/generate", json={"model": model["name"], "keep_alive": 0}, timeout=30)
            unloaded.append(model["name"])
    return unloaded


def gpu_free_bytes() -> int:
    import torch

    if not torch.cuda.is_available():
        return 0
    free, _ = torch.cuda.mem_get_info()
    return free


class QwenTranscriber:
    """Qwen3-ASR through transformers, in bfloat16. Loaded on first use and taken out of memory with unload() after
    a run, so it never holds the graphics card the other models need. On a 6 GB card Ollama may already hold most of
    it: its models are then unloaded first; if there is still no room, the model runs on the processor (slower).
    """

    def __init__(self, settings: Settings) -> None:
        self.name = settings.audio_model
        self.device = settings.audio_device
        self.ollama_url = settings.ollama_url
        self.max_new_tokens = settings.audio_max_new_tokens
        self._model = None
        self._processor = None

    def _pick_device(self) -> str:
        if self.device:
            return self.device
        if gpu_free_bytes() >= GPU_NEEDED_BYTES:
            return "cuda"
        if gpu_free_bytes() and free_ollama(self.ollama_url):
            time.sleep(1)  # Ollama frees the memory just after it answers
            if gpu_free_bytes() >= GPU_NEEDED_BYTES:
                return "cuda"
        log.warning("not enough graphics memory for %s: transcribing on the processor", self.name)
        return "cpu"

    def _load(self) -> None:
        import torch
        from transformers import AutoProcessor, Qwen3ASRForConditionalGeneration

        device = self._pick_device()
        self._processor = AutoProcessor.from_pretrained(self.name)
        self._model = Qwen3ASRForConditionalGeneration.from_pretrained(
            self.name, dtype=torch.bfloat16).to(device).eval()

    def transcribe(self, samples: np.ndarray) -> tuple[str, str | None]:
        import torch

        if self._model is None:
            self._load()
        model, processor = self._model, self._processor
        inputs = processor.apply_transcription_request(audio=samples, prompt=CONTEXT)
        inputs = inputs.to(model.device, model.dtype)
        with torch.inference_mode():
            out = model.generate(**inputs, max_new_tokens=self.max_new_tokens)
        new = out[0, inputs["input_ids"].shape[1]:]
        parsed = processor.decode(new, return_format="parsed")
        return parsed["transcription"].strip(), parsed["language"]

    def unload(self) -> None:
        """Free the graphics card (or the RAM). The next statement loads the model again (a few seconds)."""
        if self._model is None:
            return
        import torch

        self._model, self._processor = None, None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def transcribe_wav(data: bytes, transcriber: Transcriber, max_seconds: float) -> Transcript:
    samples, seconds = read_wav(data, max_seconds)
    text, language = transcriber.transcribe(samples)
    return Transcript(text=text, language=language, seconds=seconds)


def transcript_record(path: str, t: Transcript, model: str) -> Evidence:
    """The record of one transcribed statement."""
    expected = t.language in EXPECTED_LANGUAGES
    heard = t.language or "an unknown language"
    claim = (f"The voice statement ({t.seconds:.0f} s, {heard}) says: \"{t.text}\"" if t.text
             else f"The voice statement ({t.seconds:.0f} s) has no speech the model could hear")
    if t.text and not expected:
        claim += f". {heard} is not a language the portal expects: a person should listen to it"
    return Evidence(evidence_id="ev-audio-transcript", source_type="audio", source_ref=path,
                    confidence=CONFIDENCE if t.text and expected else 0.3, claim=claim,
                    attributes={"text": t.text, "language": t.language, "seconds": t.seconds, "model": model,
                                "expected_language": expected})


def voice_path(claim: ClaimRow) -> str | None:
    """The claim's voice statement: the file sent in the voice slot."""
    return next((p for p in claim.attachments if slot_of(p) == VOICE_SLOT), None)


def run_audio_agent(session: Session, claim_id: str, transcriber: Transcriber, settings: Settings,
                    reader: StatementReader | None = None) -> None:
    """Transcribe the claim's voice statement, read its facts (date, place, damage... with `reader`), and store the
    records. A claim without a statement gets none. A statement the agent cannot read raises: the pipeline turns it
    into an error record (guarded), and a person listens. When only the facts fail (the document model is down),
    the transcript is kept and the run is marked as an error.
    """
    claim = session.get(ClaimRow, claim_id)
    path = voice_path(claim) if claim else None
    if path is None:
        return
    stored = session.get(AttachmentFileRow, path)
    if stored is None:
        raise AudioError(f"the voice statement {path} is listed but its file is not stored")
    started = time.time()
    t = transcribe_wav(stored.content, transcriber, settings.audio_max_seconds)
    records, errors = [transcript_record(path, t, transcriber.name)], []
    model = transcriber.name
    if reader is not None and t.text and t.language in EXPECTED_LANGUAGES:
        if hasattr(transcriber, "unload"):
            transcriber.unload()  # the graphics card goes to the document model now
        try:
            records += statement_records(path, t.text, reader.read(t.text), reader.model)
            model = f"{transcriber.name} + {reader.model}"
        except ExtractionError as exc:
            errors.append(f"the facts of the statement could not be read: {exc}")
    save_agent_result(session, claim_id, AUDIO_AGENT, records, errors, model=model,
                      seconds=round(time.time() - started, 2))


def transcript_of(session: Session, claim_id: str) -> str | None:
    """The text of the claim's transcribed statement, if any (for the side reader)."""
    from vericlaim.evidence_store import load_agent_result

    _, records = load_agent_result(session, claim_id, AUDIO_AGENT)
    return next((r.attributes.get("text") for r in records if r.evidence_id == "ev-audio-transcript"), None) or None
