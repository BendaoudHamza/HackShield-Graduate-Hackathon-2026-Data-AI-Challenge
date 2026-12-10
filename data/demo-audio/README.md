# Synthetic voice statements (demo data)

Four short clips spoken by **Windows text-to-speech voices**, made for the demo and the voice
tests. They are **synthetic**: no real person's voice and no personal data. Each file name ends
in `-synthetic`.

| File | Voice | Language | What it says | Case |
|---|---|---|---|---|
| `clip1-fr-consistent-synthetic.wav` | Microsoft Hortense | fr-FR | « Hier soir une voiture m'a percuté à un feu rouge, un panneau est enfoncé, le devis est de mille deux cents euros. » | Agrees with PHO-001 |
| `clip2-fr-amount-synthetic.wav` | Microsoft Hortense | fr-FR | Same, but « trois mille euros » | Amount differs from the form (1 200 EUR) |
| `clip3-fr-severity-synthetic.wav` | Microsoft Hortense | fr-FR | « … Les dégâts sont très importants, le devis est de mille deux cents euros. » | Says major damage; the photo shows one dent |
| `clip4-en-consistent-synthetic.wav` | Microsoft Zira | en-US | "Yesterday evening another car hit me at a traffic light. One panel is dented and the repair quote is one thousand two hundred euros." | Agrees with PHO-001, in English |

The exact texts, voices and expected differences are in [clips.json](clips.json).

## Demo claims

[claims.json](claims.json) holds **PHO-AUD-001, PHO-AUD-002 and PHO-AUD-003**: the PHO-001 claim
(same form, same VehiDE photo, same repair quote, policy [POL-PHO-AUD](policies.json)) with clip 1,
2 or 3 attached as a voice statement. [expected.json](expected.json) gives the expected outcome:
PHO-AUD-001 as PHO-001 (covered); PHO-AUD-002 and PHO-AUD-003 go to **human review** (C-04) because
the voice statement seems to differ from the form. A difference never sends a claim to fraud
review: automatic transcription can mishear, so a person listens to the recording.

The photo is a VehiDE image (Apache 2.0, not committed; see `data/vehide/README.md`). Without it the
claims still run, with the photo missing.

## Regenerate

On Windows (System.Speech, built in), from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File data/demo-audio/generate_clips.ps1
```

16 kHz, 16-bit mono WAV. Voices differ between Windows installs, so regenerated files may not be
byte-identical.

## Limits

Text-to-speech audio is clean: no noise, accent, hesitation or phone-line compression. Results on
these clips (`results/audio/metrics.json`, `python -m eval.audio_eval`) are optimistic for real
calls. Common Voice (see [DATASETS.md](../../DATASETS.md)) is the next test set.
