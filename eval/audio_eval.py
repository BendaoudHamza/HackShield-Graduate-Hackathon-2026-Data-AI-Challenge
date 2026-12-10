"""Voice evaluation on the four synthetic clips of data/demo-audio/.

For each clip and each configuration (Whisper size, device, precision): the transcript, the word
error rate against the script (clips.json), the mean transcription time (after one warm-up run),
whether the pipeline flags exactly the expected voice/form differences when the clip is attached to
the PHO-001 claim (form, photo, repair quote), and which spoken values the word-confidence gate held
back as unclear. Output: results/audio/metrics.json.

The clips are Windows text-to-speech voices: clean, studio-like audio. Real phone or street
recordings are harder; Common Voice (DATASETS.md) is the next test set. Four clips are a smoke
test, not a measurement of accuracy.

    python -m eval.audio_eval                                   # small CPU, medium GPU, medium CPU
    python -m eval.audio_eval --configs small:cpu:int8 --keep   # one configuration, keep the others
"""

import argparse
import json
import os
import re
import shutil
import statistics
import tempfile
import time
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vericlaim.agents.audio import MIN_WORD_PROBABILITY
from vericlaim.chat import parse, voice
from vericlaim.config import RESULTS_DIR
from vericlaim.orchestrator import run_claim

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIO_DIR = REPO_ROOT / "data" / "demo-audio"
OUT = RESULTS_DIR / "audio" / "metrics.json"
BASE_CLAIM = "PHO-AUD-001"  # PHO-001's form, photo and repair quote; only the clip changes
RUNS = 3
CONFIGS = "small:cpu:int8,medium:cuda:float16,medium:cpu:int8"  # model:device:compute_type
UNCLEAR_BY_CODE = {"audio_amount_unclear": "amount", "audio_date_unclear": "date"}
FIELD_BY_CODE = {
    "audio_date_mismatch": "date",
    "audio_amount_mismatch": "amount",
    "audio_type_mismatch": "type",
    "audio_severity_mismatch": "severity",
}
NOTE = (
    "Synthetic Windows text-to-speech voices (Microsoft Hortense fr-FR, Microsoft Zira en-US): clean "
    "audio with no noise, accent or hesitation, so these numbers are optimistic for real phone calls. "
    "Four clips are a smoke test, not an accuracy measurement; Common Voice (DATASETS.md) is the next "
    "test set. Decoding: beam 5, temperature 0, a short claim-domain initial prompt, word timestamps; an "
    "amount or date is compared only when each word carrying the value (digits, number words; day, "
    "month, relative words) has probability >= 0.6 (currency and filler words are not gated), "
    "otherwise it is reported as unclear (no flag, the handler is asked to listen). WER is computed "
    "after lower-casing, "
    "removing punctuation and writing numbers as digits "
    "on both sides ('mille deux cents' = '1200'), so a misheard number counts as one wrong word."
)


def normalise(text: str) -> list[str]:
    """Words for WER: lower case, numbers as digits, no punctuation or currency signs."""
    text = parse.words_to_digits(text.lower())
    text = re.sub(r"(\d)[\s  .](?=\d{3}\b)", r"\1", text)  # "1 200" / "1.200" -> "1200"
    text = re.sub(r"€\s*(\d+)", r"\1 euros", text)  # "€1200" is said "1200 euros"
    text = text.replace("€", " euros ").replace("’", "'")
    text = unicodedata.normalize("NFC", text)
    return re.findall(r"[\w']+", text)


def wer(reference: str, hypothesis: str) -> float:
    """Word error rate: (substitutions + deletions + insertions) / reference words."""
    ref, hyp = normalise(reference), normalise(hypothesis)
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return round(d[len(hyp)] / max(1, len(ref)), 3)


def _claim_with_clip(tmp: Path, clip_file: str) -> Path:
    """A copy of PHO-AUD-001 in `tmp` with `clip_file` as its voice statement (repo data untouched)."""
    records = json.loads((AUDIO_DIR / "claims.json").read_text(encoding="utf-8"))
    record = next(r for r in records if r["claim_id"] == BASE_CLAIM)
    folder = tmp / clip_file.split(".")[0]
    (folder / "attachments").mkdir(parents=True)
    attachments = []
    for a in record["attachments"]:
        src = (AUDIO_DIR / a).resolve()
        if src.suffix == ".wav":
            shutil.copy2(AUDIO_DIR / clip_file, folder / clip_file)
            attachments.append(clip_file)
        elif a.startswith("attachments/"):
            shutil.copy2(src, folder / a)
            attachments.append(a)
        else:  # the VehiDE photo stays where it is (an allowed attachment root)
            attachments.append(str(src))
    (folder / "claims.json").write_text(
        json.dumps([{**record, "attachments": attachments}], indent=2), encoding="utf-8"
    )
    shutil.copy2(AUDIO_DIR / "policies.json", folder / "policies.json")
    return folder / "claims.json"


def evaluate_model(config: str, clips: list[dict[str, Any]], runs: int = RUNS) -> dict[str, Any]:
    model, device, compute = (config.split(":") + ["", ""])[:3]
    os.environ[voice.MODEL_ENV] = model
    os.environ[voice.DEVICE_ENV] = device or "cpu"
    os.environ[voice.COMPUTE_ENV] = compute or ("float16" if device == "cuda" else "int8")
    voice.reset()
    started = time.perf_counter()
    voice.transcribe(AUDIO_DIR / clips[0]["file"], clips[0]["lang"], use_cache=False)  # loads the model
    load_and_first = round(time.perf_counter() - started, 2)
    rows = []
    with tempfile.TemporaryDirectory(prefix="vericlaim-audio-eval-") as tmp:
        for clip in clips:
            path = AUDIO_DIR / clip["file"]
            voice.transcribe(path, None, use_cache=False)  # warm-up for this clip
            times, out = [], {}
            for _ in range(runs):
                out = voice.transcribe(path, None, use_cache=False)  # language detected, as in the pipeline
                times.append(out["transcribe_s"])
            res = run_claim(_claim_with_clip(Path(tmp), clip["file"]), claim_id=BASE_CLAIM, out_root=None)
            codes = {
                i.split("]", 1)[1].split("(", 1)[0].strip() for i in res.store.consistency.issues if "]" in i
            }
            flagged = sorted(FIELD_BY_CODE[c] for c in codes if c in FIELD_BY_CODE)
            expected = sorted(clip["expected_mismatches"])
            rows.append(
                {
                    "clip": clip["id"],
                    "file": clip["file"],
                    "lang": clip["lang"],
                    "case": clip["case"],
                    "reference": clip["text"],
                    "transcript": out["text"],
                    "language_detected": out["language"],
                    "duration_s": out["duration_s"],
                    "wer": wer(clip["text"], out["text"]),
                    "transcribe_s_mean": round(statistics.mean(times), 2),
                    "transcribe_s_runs": times,
                    "real_time_factor": round(statistics.mean(times) / out["duration_s"], 2),
                    "expected_mismatches": expected,
                    "flagged_mismatches": flagged,
                    "detected_as_expected": flagged == expected,
                    "unclear": sorted(UNCLEAR_BY_CODE[c] for c in codes if c in UNCLEAR_BY_CODE),
                    "low_quality": "audio_low_quality" in codes,
                    "decision": res.decision.decision,
                    "route": res.decision.route,
                    "rule": res.decision.rule_fired,
                    "fraud_route": res.decision.route == "fraud_review",
                }
            )
    return {
        "config": f"{voice.model_name()}:{voice.device()}:{voice.compute_type()}",
        "model": model,
        "device": voice.device(),
        "compute_type": voice.compute_type(),
        "model_load_and_first_clip_s": load_and_first,
        "runs_per_clip": runs,
        "mean_wer": round(statistics.mean(r["wer"] for r in rows), 3),
        "mean_transcribe_s": round(statistics.mean(r["transcribe_s_mean"] for r in rows), 2),
        "detected_as_expected": sum(r["detected_as_expected"] for r in rows),
        "any_fraud_route": any(r["fraud_route"] for r in rows),
        "clips": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--configs", default=CONFIGS, help="comma-separated model:device:compute_type")
    ap.add_argument("--runs", type=int, default=RUNS)
    ap.add_argument(
        "--keep",
        action="store_true",
        help="keep the other configurations already in the output (WER recomputed from the stored text)",
    )
    args = ap.parse_args()
    if not voice.available():
        raise SystemExit("faster-whisper is not installed: pip install -r requirements-voice.txt")
    clips = json.loads((AUDIO_DIR / "clips.json").read_text(encoding="utf-8"))
    configs = [c.strip() for c in args.configs.split(",") if c.strip()]
    results = [evaluate_model(c, clips, args.runs) for c in configs]
    done = {r["config"] for r in results}
    if args.keep and OUT.is_file():
        for old in json.loads(OUT.read_text(encoding="utf-8"))["models"]:
            old.setdefault("config", f"{old['model']}:{old['device']}:{old['compute_type']}")
            if old["config"] in done:
                continue
            for row in old["clips"]:
                row["wer"] = wer(row["reference"], row["transcript"])
            old["mean_wer"] = round(statistics.mean(r["wer"] for r in old["clips"]), 3)
            results.append(old)
    order = CONFIGS.split(",")
    results.sort(key=lambda m: order.index(m["config"]) if m["config"] in order else len(order))
    out = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "shipped_model": voice.DEFAULT_MODEL,
        "auto_choice": (
            f"{voice.GPU_MODEL} on cuda float16 when a GPU is usable, else {voice.DEFAULT_MODEL} on CPU int8"
        ),
        "min_word_probability": MIN_WORD_PROBABILITY,
        "note": NOTE,
        "models": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for m in out["models"]:
        print(f"{m['config']}: mean WER {m['mean_wer']}, {m['mean_transcribe_s']} s per clip")
        for r in m["clips"]:
            print(
                f"  {r['clip']}: WER {r['wer']}, {r['transcribe_s_mean']} s, "
                f"flagged {r['flagged_mismatches']} (expected {r['expected_mismatches']}), "
                f"unclear {r.get('unclear', [])}, {r['route']}  | {r['transcript']}"
            )
    print(f"wrote {OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
