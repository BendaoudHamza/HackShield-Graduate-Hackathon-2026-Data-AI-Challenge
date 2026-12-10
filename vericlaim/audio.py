"""Audio specialist: the claimant's spoken declaration (optional modality).

  1. transcription, 100 % local:  faster-whisper  ->  transformers Whisper  ->  a transcript file
     (`<audio>.txt` next to the audio, or an attachment of type "audio_transcript").
     Weights: models/whisper/ (python scripts/download_models.py --whisper). No cloud API.
  2. facts from the transcript, deterministic rules: dates said, sides / parts of the car, amounts,
     intensity words.
  3. evidences in the EvidenceStore (source_type "audio"); consistency.py cross-checks them with the
     form, the photos and the repair estimate (audio_date_mismatch, audio_zone_mismatch).

A missing transcription engine is NOT the claimant's fault: it is recorded as information and never
blocks the case. An unreadable / empty audio file is a `low_quality` evidence (human review).
"""
from __future__ import annotations

import os
import re
import threading
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

from .config import MODELS_DIR
from .evidence_store import Evidence, EvidenceStore

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac"}
WHISPER_DIR = Path(os.environ.get("VERICLAIM_WHISPER_DIR", MODELS_DIR / "whisper"))
MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
          "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
SIDES = {"front": ("avant", "devant", "pare-choc avant", "capot", "phare", "calandre", "front"),
         "rear": ("arriere", "derriere", "coffre", "hayon", "feu arriere", "rear", "back"),
         "left": ("gauche", "left"), "right": ("droite", "droit", "right")}
INTENSITY = ("grave", "enorme", "total", "totale", "detruit", "detruite", "important", "tres fort", "violent")


def _n(t: str) -> str:
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


# ------------------------------------------------------------------ transcription
class Transcriber:
    _lock = threading.Lock()
    _fw = None
    _hf = None

    def status(self) -> dict[str, Any]:
        st = {"faster_whisper": False, "transformers_whisper": False, "model_dir": str(WHISPER_DIR)}
        try:
            import faster_whisper  # noqa: F401
            st["faster_whisper"] = (WHISPER_DIR / "faster").exists()
        except ImportError:
            pass
        st["transformers_whisper"] = (WHISPER_DIR / "hf" / "config.json").exists()
        return st

    def transcribe(self, path: Path) -> tuple[str, str] | None:
        """(text, engine) or None when no local engine/weights are available."""
        side = path.with_suffix(".txt")
        if side.exists():
            return side.read_text("utf-8", errors="replace"), "transcript-file"
        st = self.status()
        if st["faster_whisper"]:
            try:
                with self._lock:
                    if Transcriber._fw is None:
                        from faster_whisper import WhisperModel
                        # int8 on CPU: about 4x lighter than float32 for a negligible accuracy loss
                        # on short declarations; no GPU needed on the claim handler's laptop.
                        Transcriber._fw = WhisperModel(str(WHISPER_DIR / "faster"), device="cpu", compute_type="int8")
                # language=None: customers mix French, Darija and English; Whisper detects it.
                # vad_filter skips silences, which otherwise produce invented sentences.
                segs, _info = Transcriber._fw.transcribe(str(path), language=None, vad_filter=True)
                return " ".join(s.text.strip() for s in segs), "faster-whisper (local)"
            except Exception:  # noqa: BLE001
                pass
        if st["transformers_whisper"]:
            try:
                with self._lock:
                    if Transcriber._hf is None:
                        from transformers import pipeline
                        Transcriber._hf = pipeline("automatic-speech-recognition", model=str(WHISPER_DIR / "hf"),
                                                   device=-1, chunk_length_s=30)
                out = Transcriber._hf(str(path), generate_kwargs={"task": "transcribe"})
                return str(out.get("text", "")), "whisper (transformers, local)"
            except Exception:  # noqa: BLE001
                pass
        return None


# ------------------------------------------------------------------ facts
def facts(text: str, incident_year: int | None = None) -> dict[str, Any]:
    t = _n(text)
    dates = []
    for m in re.finditer(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b", t):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            dates.append(date(y, mo, d).isoformat())
        except ValueError:
            pass
    for m in re.finditer(r"\b(\d{1,2}|premier|1er)\s+(" + "|".join(MONTHS) + r")(?:\s+(\d{4}))?", t):
        d = 1 if m.group(1) in ("premier", "1er") else int(m.group(1))
        y = int(m.group(3)) if m.group(3) else incident_year
        if y:
            try:
                dates.append(date(y, MONTHS[m.group(2)], d).isoformat())
            except ValueError:
                pass
    sides = sorted({s for s, words in SIDES.items() if any(re.search(rf"\b{re.escape(w)}\b", t) for w in words)})
    amounts = [float(a.replace(" ", "").replace(",", ".")) for a in
               re.findall(r"(\d[\d ]{2,7}(?:[.,]\d+)?)\s*(?:euros?|eur|dirhams?|dh|mad)\b", t)]
    from .parts import parse_parts_list
    parts = [p.label for p in parse_parts_list(t)][:8]
    return {"dates_mentioned": sorted(set(dates)), "sides_mentioned": sides, "amounts_mentioned": amounts,
            "parts_mentioned": parts, "intensity_words": [w for w in INTENSITY if w in t],
            "third_party_mentioned": bool(re.search(r"\b(autre (voiture|vehicule|conducteur)|il m.a|percute|heurte)", t))}


# ------------------------------------------------------------------ agent
_TR: Transcriber | None = None


def get_transcriber() -> Transcriber:
    global _TR
    if _TR is None:
        _TR = Transcriber()
    return _TR


def audio_agent(atts, store: EvidenceStore, incident_date: str | None = None,
                transcriber: Transcriber | None = None) -> list[dict[str, Any]]:
    tr = transcriber or get_transcriber()
    out = []
    year = None
    try:
        year = date.fromisoformat(str(incident_date)).year
    except (TypeError, ValueError):
        pass
    for k, att in enumerate([a for a in atts if a.kind in ("audio", "audio_transcript")], 1):
        sfx = "" if k == 1 else f"-{k}"
        ref = att.path.name
        if att.issues:
            store.add(Evidence(f"ev-audio-declaration{sfx}-low-quality", "audio",
                               f"Declaration audio {ref} inexploitable : {'; '.join(att.issues)}.", 1.0, ref,
                               {"usable": False, "issues": att.issues}, "ingest-check"))
            out.append({"file": ref, "status": "low_quality"})
            continue
        if att.kind == "audio_transcript":
            res = (att.path.read_text("utf-8", errors="replace"), "transcript-file")
        else:
            res = tr.transcribe(att.path)
        if res is None:
            store.add(Evidence(f"ev-audio-declaration{sfx}-not-transcribed", "audio",
                               f"Declaration audio {ref} recue mais non transcrite : aucun moteur Whisper local installe "
                               "(information, ne bloque pas le dossier).", 1.0, ref,
                               {"usable": None, "reason": "no_local_asr"}, "none"))
            out.append({"file": ref, "status": "not_transcribed"})
            continue
        text, engine = res
        text = " ".join(text.split())
        if len(text) < 15:
            store.add(Evidence(f"ev-audio-declaration{sfx}-low-quality", "audio",
                               f"Declaration audio {ref} : transcription vide ou inaudible.", 0.9, ref,
                               {"usable": False, "engine": engine}, engine))
            out.append({"file": ref, "status": "low_quality", "engine": engine})
            continue
        f = facts(text, year)
        conf = 0.95 if engine == "transcript-file" else 0.75
        store.add(Evidence(f"ev-audio-declaration{sfx}", "audio",
                           f"Declaration orale ({engine}) : \"{text[:400]}\"", conf, ref,
                           {"transcript": text[:4000], "engine": engine, **f}, engine))
        out.append({"file": ref, "status": "ok", "engine": engine, "transcript": text[:4000], **f})
    return out
