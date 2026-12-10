# Privacy and ethics notes

The main Responsible AI page is [ETHICS.md](ETHICS.md). This page holds the privacy details, in
particular the VehiDE plate-stamp blur.

## Data in the repository

- All claims, forms, policies and estimates are synthetic. There are no real people, vehicles, addresses or signatures.
- No secrets are committed: no `kaggle.json`, no `.env`, and no API is used.
- VehiDE photos (Kaggle, Apache 2.0) are **never committed**. The photo claims in `data/demo-photo-claims/` reference them by relative path, inside a local download.

## The VehiDE stamp

Every VehiDE photo has a text stamp burnt into its top-left corner with three lines:

- the insurer's inspector login (`GDV: ...`, sometimes an email address);
- the vehicle's licence plate (`BKS: ...`);
- the date and time of the inspection (`Thời gian: ...`).

That is personal data. VeriClaim handles it like this:

| Where a photo appears | What we do |
|---|---|
| Demo app (photo card) | The stamp region is pixelated and blurred before display (`demo.draw_detections` → `vision.blur_stamp`). It is the only way the app shows a photo. |
| Annotated copies `results/<claim>/vision/*_pred.jpg` | Same blur. These files are also gitignored. |
| Figures for the report or slides | Make them only from the blurred copies above, or with `vision.privacy_copy()`, which blurs without drawing boxes. |
| Detector input | The **original** file. Blurring only changes what people see, never what the model sees, so the results are the same. |

The region defaults to the top 12% of the height by 45% of the width. Measured on 800x600, 1066x600 and 1632x1224 photos, the stamp fits within about the top 8% by 35%. Override the region with `VERICLAIM_STAMP_REGION="w,h"` (fractions of the photo).

Not covered: the Ultralytics training plots `results/vision/test_val_batch*_{labels,pred}.jpg` are photo mosaics produced by the training run, and their stamps are **not** blurred. They are gitignored and must not be used in the report or slides.

Licence plates or people visible elsewhere in a photo (not in the stamp) are not detected or blurred. Only the stamp is handled.

## Voice

A voice is personal data: it identifies a person, and a statement can carry health or location
details. The voice features are built so that the recording stays with the claim and nowhere else.

- **Processed on this machine.** Speech-to-text runs locally with faster-whisper (CPU, or the local GPU when one is usable). No audio and
  no transcript is sent to any external service. The Whisper model is downloaded once to the local
  Hugging Face cache; nothing is uploaded.
- **Chat dictation.** The recording is written to a temporary folder, transcribed and deleted at
  once (`/api/chat/voice`). Only the text comes back, into the message box; the client reads it,
  corrects it and decides whether to send it. Sent messages are marked "dicté" in the transcript.
- **Voice statement.** The optional recording is stored only in the claim's runtime folder
  (`runtime/claims/<id>/attachments/voice-statement.*`, gitignored) and served only to the handler
  page of that claim. Its transcript is part of the claim's EvidenceStore.
- **In the repository:** only the four synthetic text-to-speech clips of `data/demo-audio/` (no real
  voice). Tests use a fake transcriber or these clips.
- **What a real deployment needs** and the prototype does not have: explicit consent before
  recording (with the purpose stated and a way to file without voice, which is always possible
  here), a retention period (for example the claim's retention period, then deletion of the audio
  while the transcript stays in the file), access limited to the handlers of that claim, and the
  right to have the recording deleted. Voice must not be used to identify or profile the speaker:
  no voice biometrics, emotion or "stress" detection.
- **Switch it off:** `VERICLAIM_VOICE=off`, or do not install `requirements-voice.txt`; the app then
  hides every microphone control.

## Decisions about people

- Fraud output is a **risk score with signals**, never an accusation. Every `fraud_review` route goes to a person.
- Missing or unusable evidence, an unavailable vision model and any recorded error all route to human review (C-03). The system never refuses a claim because of a gap in its own processing.
- No decision is final: the output is a draft for an insurance handler, not a real insurance decision.
