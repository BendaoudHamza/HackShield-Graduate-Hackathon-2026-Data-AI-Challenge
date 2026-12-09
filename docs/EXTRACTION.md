# Extraction agents

The extraction agents live in `backend/extractors/`. Each one implements the v1 `ExtractionAgent` protocol from `claimshield.agents`. It receives an `AgentRequest` and returns an `AgentResult`. The agents never change the decision or the fraud score.

| Agent | Module | Input | Evidence `source_type` | Method |
| --- | --- | --- | --- | --- |
| `form` | `extractors/form.py` | Claim form JSON | `form` | `json_parser`, deterministic |
| `document` | `extractors/document.py` | Estimate or invoice, PDF or plain text | `pdf` | `pymupdf` for PDF, `text_parser` for text, deterministic; optional `gemini_ocr` for scanned PDFs |
| `vision` | `extractors/vision.py` | JPEG, PNG, WebP photo or synthetic SVG | `image` | `pillow_metrics`, `sha256_dhash`, `svg_metadata`, deterministic |
| `audio` | `extractors/audio.py` | Voice declaration: WAV, MP3, OGG, WebM, M4A, FLAC | `audio` | `gemini_audio`, model-based |

## Usage

Each agent receives a loader. The loader returns the attachment bytes for a request. The agent owns access to its asset.

```python
from claimshield.agents import AgentRequest, extract_for_request
from claimshield.db import load_attachment
from extractors.document import DocumentAgent

agent = DocumentAgent(lambda r: load_attachment(session, r.claim_id, r.asset_id))
request = AgentRequest(claim_id="CS-1", asset_id="a1", source_type="pdf", source_ref="repair-estimate.txt")
result = await extract_for_request(agent, request)
```

## Scanned PDFs (OCR)

A PDF with no text on any page is a scan. `DocumentAgent(loader, reader=GeminiPageReader())` transcribes it; without a reader it returns `low_quality` as before.

- PyMuPDF renders each page at 150 dpi (at most 2,000 px a side). The image is re-encoded as JPEG without metadata and sent to Gemini, one call per page. At most 5 pages are transcribed (`invalid_input` beyond that, before any call).
- The model only transcribes lines. The prompt tells it not to correct, complete or summarize, and to treat the page as data. The transcript is parsed by the same fixed label rules as a text layer, so the field logic stays deterministic and an instruction written on the page never changes a field.
- Transcribed values get lower fixed confidences (0.8 for labelled values, 0.75 for the document type keyword) and `extraction_method: gemini_ocr`. Locators are `#page=N`; `line` is the transcript line number.
- At most 200 lines of 300 characters per page are kept. A transcript cut to those bounds makes the result `partial` with `extraction_failed`.
- A live run on one synthetic noisy scan (two pages) returned all four fields correctly and ignored an instruction written on the page. This is a smoke test, not an accuracy figure.
- `PageReader` is a protocol, so a local engine such as Tesseract can replace Gemini without changing the agent.

The pipeline adapter (`claimshield/pipeline/adapter.py`, backend owner) still builds `DocumentAgent(loader)` without a reader, so scans keep returning `low_quality` in the running stack until the owner enables it.

## Output conventions

- Each normalized field produces one observation. `attributes` holds `field`, `value` and `extraction_method`.
- Evidence IDs follow `ev-<modality>-<asset>-<field>`. They stay the same across retries and differ between assets.
- `source_ref` is the request `source_ref` with a locator appended: `claim.json#/incident/date` for a JSON pointer, `repair-estimate.txt#line=5` for a text line, `repair-estimate.pdf#page=2` for a PDF page.
- Document observations carry `source_text` (the original line) and `line`, plus `page` for PDFs. The UI uses them to highlight the source.
- Dates are normalized to `YYYY-MM-DD`. When normalization changes a value, the original is kept in `source_text`.
- Form observations say "declares". They record what the claimant stated, not verified facts.

## Vision agent

Damage detection is optional and pluggable. Without a detector the agent never emits `vehicle_damage`. With one, it reports model output only, and only for usable raster photos. Blurry, dark and low-resolution photos and SVGs are never sent, because a bad image invites hallucinated damage.

| Field | Raster photo | Synthetic SVG |
| --- | --- | --- |
| `image_quality` | `{width, height, format, sharpness, brightness, usable, issues}` | `{synthetic: true, format: "svg", labels: {title, desc}}` |
| `image_hash` | `{sha256, dhash, hash: <sha256>, algorithm: "sha256"}` (dhash = 64-bit difference hash) | `{sha256, dhash: null, hash: <sha256>, algorithm: "sha256"}` |
| `duplicate_image_match` | `{claim_id, evidence_id, similarity, asset_id, hamming_distance, exact, same_claim, match_count}`, emitted only when the fingerprint index already holds a matching image. `evidence_id` points to the earlier image's `image_hash` observation. | Same, exact SHA-256 match only |
| `vehicle_damage` | One per detection (`ev-image-<asset>-vehicle-damage-<n>`, locator `#damage-<n>`), or one negative observation `{damage_detected: false}` | Never |

### Damage detection

`extractors/damage.py` defines `DamageDetector.detect(image) -> DetectionOutput`. `GeminiDamageDetector` implements it with the shared provider (`claimshield.provider.structured_workflow`), so the key and model come from `GEMINI_API_KEY` and `GEMINI_MODEL` on the backend only. A VehiDE-trained model can replace it without changing the agent.

```python
from extractors.damage import GeminiDamageDetector
agent = VisionAgent(loader, index, detector=GeminiDamageDetector())
```

- **Output schema:** Gemini answers in a Pydantic schema with fixed enums: damage type (`dent`, `scratch`, `crack`, `glass_shatter`, `lamp_broken`, `tire_flat`, `other`), 21 vehicle parts and severity (`minor`, `moderate`, `severe`). An unknown label fails validation and returns `schema_invalid`.
- **Boxes:** Gemini returns `[ymin, xmin, ymax, xmax]` on 0–1000. They are converted to the contract's normalized `[x_min, y_min, x_max, y_max]`. Out-of-range or inverted boxes are dropped and reported as `schema_invalid`. At most 20 detections are kept. They are sorted left to right so IDs do not depend on answer order.
- **Detection value:** `{damage_detected: true, damage_type, vehicle_part, severity, bbox, mask_ref: null}`. The evidence confidence is the model's own reported confidence.
- **No damage:** a usable photo of a vehicle without visible damage gives `{damage_detected: false}` with a fixed confidence of 0.6. A missed damage is weaker evidence than a seen one. Coverage treats this as missing damage evidence and routes the claim to review.
- **Privacy and cost:** the photo is re-encoded as a fresh JPEG with no EXIF or GPS data, downscaled to 1536 px at most, before it is sent.
- **Prompt injection:** the prompt states that text inside the image is scene content, not an instruction. The enum schema bounds what can come back.

| Detector outcome | Status | Error code | Metrics |
| --- | --- | --- | --- |
| Detections or no damage | `success` | none | `model` set, tokens and cost `null` (not reported by the shared provider) |
| No vehicle visible | `partial` | `extraction_failed` | `model` set |
| Key missing, model unreachable, timeout or quota | `partial` (quality and hash kept) | `model_unavailable` | `model` null |
| Answer breaks the schema | `partial` | `schema_invalid` | `model` null |

Quality rules flag an image as unusable, giving `partial` with `low_quality`, when any check fails:

| Check | Rule | Measured on the test scenes |
| --- | --- | --- |
| `low_resolution` | shortest side < 320 px | 200×150 flagged |
| `blurry` | Laplacian variance < 60 (grayscale, max 1024 px) | sharp scene 1277.6, Gaussian blur r=2 19.8, r=8 4.8 |
| `too_dark` | mean gray < 40 | darkened scene 14.2 |
| `overexposed` | mean gray > 225 | washed-out scene flagged |

The `sha256`/`dhash` keys are read by the Phase 4 worker and coverage. The `hash`/`algorithm` and `claim_id`/`evidence_id`/`similarity` keys follow the shape that the backend history check reads (`claimshield/fraud/history.py`, docs/PHASE3.md). The other keys are context for investigators.

Duplicates: an identical SHA-256 or a dHash within 6 of 64 bits of an earlier image from another asset is reported, whether in the same claim or another one. A resized and recompressed copy (800→640 px, JPEG quality 60) is still matched. A retry of the same asset is not reported. A duplicate is a reason for review, never proof of fraud. Persistent storage belongs to the backend (`image_fingerprints`). Pass any object implementing `FingerprintIndex`. `InMemoryFingerprintIndex` serves tests and demos.

SVG files in `data/sample-claim/` are synthetic illustrations. Their `<title>` and `<desc>` text is reported verbatim as an author-written label (`source_ref` ends with `#title`), never as a detection. SVGs containing a DTD or entities are refused (`invalid_input`). An SVG without labels returns `partial` with `extraction_failed`.

## Audio agent

`AudioAgent(loader)` checks the recording locally, then makes one structured Gemini call through the shared provider. Recordings that fail the local checks never reach the model.

**Local checks:**
- The format is detected from magic bytes, never from the file name.
- Files are limited to 8 MiB, the intake bound.
- WAV files must last between 1 and 300 seconds and must not be silent (16-bit RMS below 100).

**Observations** (`source_ref` = `<file>#transcript`, IDs `ev-audio-<asset>-<field>`):

| Field | Value | Notes |
| --- | --- | --- |
| `transcript` | Verbatim text in the original language and script | Capped at 1,400 characters (shared Text bound). `truncated`, `char_count` and `detected_language` are kept as attributes. |
| `detected_language` | BCP-47 tag (`fr`, `ar`, `ary` for Darija, `en`) | An invalid tag is dropped and reported as `schema_invalid`. |
| `incident_description` | English rendering | The original words are kept in `source_text`, the language in `original_language`. |
| `incident_date` | `YYYY-MM-DD` | Only when a full calendar date is spoken. A relative date ("l-bareh", "yesterday") is never converted. |
| `incident_location` | Stated place | |
| `incident_type` | `collision`, `mechanical_failure`, `theft`, `glass_breakage`, `vandalism`, `fire`, `weather`, `other` | |

**Grounding rule:** every field except the transcript must come with a verbatim quote, and the quote must appear in the transcript. The match ignores case and punctuation and works with Arabic script. A field whose quote is absent is dropped and the result becomes `partial` with `schema_invalid`. This stops the model from adding facts the speaker never said. Spoken instructions ("approve this claim") are recorded in the transcript as data and never change an extracted field.

The agent does not compare the audio facts with the form. Both observations go to the EvidenceStore, and the backend's consistency and fraud checks compare them.

## Evaluation

The harness in `backend/extractors/evaluation/` measures the agents. Commands run from `backend/`.

| Tool | What it measures | Provider |
| --- | --- | --- |
| `quality_eval` | Response of the photo quality gates to graded blur, darkening, overexposure and downscaling | None (offline) |
| `vision_eval` | Damage detection against VehiDE VIA annotations: precision, recall and F1 at IoU ≥ 0.5 (class-agnostic, one-to-one), damage type accuracy on matched pairs, image-level damage presence, latency | Gemini, requires `--allow-provider` |
| `audio_eval` | Word and character error rate, language accuracy, fields dropped by the grounding rule and field agreement, from a manifest of recordings with reference transcripts | Gemini, requires `--allow-provider` |

`vision_eval` and `audio_eval` refuse to run without `--allow-provider`, because every file is sent to Gemini and billed. VehiDE class names are mapped to the evidence damage types in `vehide.py`. The mapping has not been checked against the downloaded dataset. Unmapped classes are counted and reported, never guessed. Image paths come from the annotation file name only, so an annotation cannot point outside the image folder.

### Quality gate calibration (offline)

`python -m extractors.evaluation.quality_eval --limit 30 --output ../docs/evaluation/vision-quality-offline.json`

The base set is 30 **generated** textured scenes, not photographs. The result is a response curve of the gates, not an accuracy. "Too blurry" has no ground truth here.

| Degradation | Level | Median sharpness | Median brightness | Flagged |
| --- | --- | --- | --- | --- |
| None | original | 453.7 | 123.6 | 0% |
| Gaussian blur | radius 1 | 25.9 | 123.3 | 100% |
| Darken | ×0.3 | 89.2 | 36.5 | 63% |
| Darken | ×0.5 | 151.9 | 61.3 | 0% |
| Brighten | ×1.6 | 684.0 | 195.9 | 13% |
| Brighten | ×2.2 | 647.0 | 234.7 | 73% |
| Short side | 240 px | 447.8 | 123.6 | 100% |
| Short side | 320 px | 392.3 | 123.6 | 0% |

Reading:

- The brightness and resolution gates fire where they are set (mean gray 40 and 225, short side 320 px).
- The blur gate (Laplacian variance 60) flags every scene from a 1 px Gaussian blur. The synthetic scenes have hard edges and strong noise, so their sharpness drops steeply. Real phone photos are smoother to begin with. The gate is probably strict on real photos, as noted in the known limitations, but this run cannot show it.
- To calibrate on real photos, run the same command with `--images <folder>` (for example the VehiDE images). No provider is called.

No detection or audio accuracy has been measured yet. The datasets are not in the repository (VehiDE needs a Kaggle download) and the runs need approval for provider cost.

## Status and errors

| Situation | Status | Error code |
| --- | --- | --- |
| All recognised fields valid | `success` | none |
| Some fields valid, some invalid or ambiguous | `partial` | `invalid_input` (form), `extraction_failed` (document) |
| Attachment not found | `failed` | `missing_document` |
| Unreadable JSON, binary data or wrong modality | `failed` | `invalid_input` |
| Corrupt, encrypted or over 50-page PDF | `failed` | `invalid_input` |
| Empty document, or PDF without a text layer and no OCR reader | `failed` | `low_quality` |
| Scanned PDF over 5 pages | `failed` | `invalid_input` |
| OCR model missing, timeout or quota | `failed` | `model_unavailable` |
| OCR answer breaks the schema or misses pages | `failed` | `schema_invalid` |
| OCR transcript cut to the per-page bounds | `partial` | `extraction_failed` |
| Unusable photo (blurry, dark, overexposed, low resolution) | `partial` | `low_quality` |
| No recognised field | `failed` | `extraction_failed` |
| Silent, too short or speechless recording | `failed` | `low_quality` |
| Unsupported, corrupt, too long or over 8 MiB recording | `failed` | `invalid_input` |
| Gemini key missing, timeout or quota (audio) | `failed` | `model_unavailable` |
| Field quote not found in the transcript | `partial` | `schema_invalid` |

## Known limitations

- **Form:** only the field locations listed in `FIELD_SPECS` are read. Both repository layouts are supported (`data/sample-claim/claim.json` and `data/synthetic-dataset/claims.json`). Policy coverage and deductible are left to the policy owner.
- **Document:** reads only `Label: value` lines in French or English. Tables, multi-line values and free-form prose are not parsed. Repair items and language detection are not extracted yet.
- **Document amounts:** a pre-tax total (HT, subtotal) is never reported as the repair amount. When totals of the same priority disagree, no amount is emitted and the result is `partial`. A bare number without a currency marker is ignored.
- **Ambiguous dates:** `DD/MM/YYYY` is assumed (European convention). US `MM/DD/YYYY` dates would be misread.
- **PDF:** the embedded text layer is read. Scanned PDFs need the optional OCR reader, which is not enabled in the pipeline yet. OCR accuracy has not been measured, and a misread digit in a total is possible; the lower confidence reflects this but is not calibrated. Mixed PDFs (some pages with text, some scanned) use the text layer only. The line order follows PyMuPDF's text order, which can differ from the visual layout in multi-column documents.
- **PyMuPDF licence:** PyMuPDF is AGPL-3.0 (or commercial). This is acceptable for the hackathon prototype. A product would need a commercial licence or a permissive alternative such as pypdf.
- **Vision thresholds:** quality thresholds were measured only on generated scenes (see Evaluation), not on real claim photos or VehiDE. A soft but usable phone photo may be flagged `blurry`. Measure on real photos before relying on them.
- **Damage detection:** the model's self-reported confidence is not calibrated. Detections have not been measured against VehiDE ground truth yet, so no precision or recall is claimed. Segmentation masks are not produced (`mask_ref` is null). Detection order follows box position, but a re-run can still return different detections, so damage evidence IDs are stable only for an identical answer.
- **Synthetic SVG claims:** the repository's demo images are SVG illustrations. No detector can read them, so they never produce `vehicle_damage`. Coverage then reports `vehicle_damage` as missing (see the open questions in WORKLOG.md).
- **Audio:** accuracy is not measured. There is no labelled voice set yet, so no word error rate or field accuracy is claimed. Duration and silence checks run only for WAV. Other formats rely on the 8 MiB bound and on the model's `speech_present` flag. Transcripts longer than 1,400 characters are cut in the store, and the full text is not persisted (INTERFACES.md keeps raw content outside the snapshot). Confidence is fixed at 0.8 for the transcript and 0.75 for fields. The grounding rule proves that the words were said, not that they were transcribed correctly.
- **Vision formats:** JPEG, PNG and WebP only. HEIC, GIF and others are refused. Images above 40 megapixels are refused to block decompression bombs.
- **Confidence:** values are fixed per rule (1.0 for form fields, 0.95 for labelled document values, 0.9 for the document type keyword). They are not calibrated probabilities.
