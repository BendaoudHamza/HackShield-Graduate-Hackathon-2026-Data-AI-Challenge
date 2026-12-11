# Local claim analysis and EvidenceStore

## Run without a Supabase login

From the repository root, install the reader dependencies.

```powershell
python -m pip install -r backend/requirements.txt
```

In a second terminal at the repository root, start the existing frontend in its local demo mode.

```powershell
cd frontend
npm.cmd run dev -- --mode demo
```

Submit a synthetic claim, choose **Vehicle photo** for the car image and **Repair estimate** for the estimate, then click **Download claim package**. From the repository root, pass that ZIP to Python. A French Windows OCR language pack provides a local option with no model downloads.

```powershell
python -m backend.analyze_claim --zip "C:\path\to\CLM-001.zip" --ocr-engine windows
python -m backend.analyze_claim --claim-id CLM-001 --ocr-engine windows
```

PaddleOCR is the default engine. For PaddleOCR, use Python 3.12, install `backend/requirements.txt` and `backend/requirements-ocr.txt` in that environment, then omit `--ocr-engine windows`. The default uses the PP-OCRv5 mobile detector and Latin recognizer. First use downloads the pretrained models. TXT and readable PDF pages are read directly. Scanned PDF pages are rendered for OCR.

The command verifies the source ZIP before storing a copy, a structured claim manifest, and the originals under `data/raw/vericlaim/<claim-uuid>/`. Each later run gets its own directory. Open `run.json` through **Evidence explorer → Open evidence report** on the claim. The estimate location shows the original OCR line and highlights its image region when available. This extraction command stores observations and issues. Earlier reports with linked comparison findings still open in the evidence explorer.

## Extract evidence from a submitted Supabase claim

For an existing project with the intake and policy catalog set up, apply the evidence migrations in order. Apply `202612110002_vericlaim_evidence.sql` first, then `202612110003_vericlaim_publish_evidence.sql`. The frontend continues to store original uploads in the private bucket. Sign in to the live frontend, submit the claim with each file's correct purpose, and use the UUID from `/claims/<uuid>`.

Set `SUPABASE_URL` and `SUPABASE_SECRET_KEY` in the ignored repository-root `.env` or in the worker environment. The URL can also come from the frontend's local configuration. The server reads the secret from the backend environment. Use the publishable key in the frontend.

```powershell
python -m backend.analyze_claim --supabase-claim-id <claim-uuid>
```

The worker retrieves the submitted form and authoritative linked policy, then downloads only documents selected by purpose. It verifies original sizes, checksums, and formats before extracting. Repair estimate documents supply the total, currency, and clearly labeled reference, date, vehicle, or repair scope. Accident declarations supply labeled accident details. Uploaded policy documents and catalog papers retain separate provenance. The originals of vehicle photos remain in the private bucket for the vehicle analyzer. The organizer's Markdown contract produces one observation per clause.

An extraction run uses one database transaction and leaves the investigation's existing decision or status intact. The worker reads the stored run and every observation back to check them against the submitted record. If publishing fails, use the saved `run.json` to retry the same run ID.

```powershell
python -m backend.analyze_claim --publish-run "C:\path\to\run.json"
```

## Evidence records and organizer JSON

| EvidenceStore field | Organizer contract |
| --- | --- |
| `evidence_id`, `source_ref` | `evidences[].evidence_id` and `source_ref` |
| `summary` | `evidences[].claim` |
| `source_type` | Claim and comparison map to `form`, and repair documents map to `pdf`. Image, contract, and audio retain their names. `attributes.source_type` preserves the exact type. |
| `kind`, `field`, typed `value`, `attachment_id`, `location`, `method`, `model_version`, `original_text` | `evidences[].attributes` |
| `evidence_links` | `evidences[].attributes.supporting_ids` |
| `confidence` | Model confidence when supplied. The organizer schema requires a number, so absent confidence exports with `confidence: 0` and `attributes.confidence_available: false`. The run and UI keep confidence absent. |
| Extraction state | The official schema uses `consistency.status: "ambiguous"` and `assessed: false` pending later comparisons. Source issues also appear in `consistency.issues`. |

`run.json` is the full report used by the investigator view. `evidence-store.json` passes the organizer schema. The schema requires a fraud score. The extraction pipeline emits `fraud.assessed: false` with a compatibility score of zero. Unknown estimates stay unknown and do not become a fraud signal. A decision component uses the validated typed values, linked observations, and explicit assessment state. It can read those records without the original attachments.

Source locations describe what the producer returned. JSON pointers refer to `claim.json`. PDF pages, text lines, and OCR lines are one-based. Boxes have the form `[x, y, width, height]` in fractions of the source image or rendered page, measured from the top left.

## Add vehicle detections

The vehicle analyzer can pass a JSON array using `--damage-json path/to/detections.json` when reopening the archived claim. Each item requires an `attachment_id` from the case, a `label`, and a normalized `bbox`. Optional keys are `part`, `confidence`, and `model_version`. The reader accepts detections only for verified vehicle images in that claim. Each detection becomes its own observation in the new run.

## Supabase mapping

The evidence migrations add `investigation_runs`, `evidence`, and `evidence_links`. A run points to the claim's existing investigation row. Its evidence can reference only attachments on the same claim. Links connect findings to observations in the same run. Trusted pipeline writes use the backend role, while an investigator can read only their own claim’s evidence. Use one database transaction to publish a validated run, with its records and links, before updating the current investigation status. The local command writes the same evidence structure to disk.
