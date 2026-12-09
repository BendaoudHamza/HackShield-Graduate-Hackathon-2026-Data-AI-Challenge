# Extraction agents

The extraction agents live in `backend/extractors/`. Each one implements the v1 `ExtractionAgent` protocol from `claimshield.agents`. It receives an `AgentRequest` and returns an `AgentResult`. The agents never change the decision or the fraud score.

| Agent | Module | Input | Evidence `source_type` | Method |
| --- | --- | --- | --- | --- |
| `form` | `extractors/form.py` | Claim form JSON | `form` | `json_parser`, deterministic |
| `document` | `extractors/document.py` | Plain-text estimate or invoice | `pdf` | `text_parser`, deterministic |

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

## Output conventions

- Each normalized field produces one observation. `attributes` holds `field`, `value` and `extraction_method`.
- Evidence IDs follow `ev-<modality>-<asset>-<field>`. They stay the same across retries and differ between assets.
- `source_ref` is the request `source_ref` with a locator appended: `claim.json#/incident/date` for a JSON pointer, `repair-estimate.txt#line=5` for a document line.
- Document observations carry `source_text` (the original line) and `line`. The UI uses them to highlight the source.
- Dates are normalized to `YYYY-MM-DD`. When normalization changes a value, the original is kept in `source_text`.
- Form observations say "declares". They record what the claimant stated, not verified facts.

## Status and errors

| Situation | Status | Error code |
| --- | --- | --- |
| All recognised fields valid | `success` | none |
| Some fields valid, some invalid or ambiguous | `partial` | `invalid_input` (form), `extraction_failed` (document) |
| Attachment not found | `failed` | `missing_document` |
| Unreadable JSON, binary data or wrong modality | `failed` | `invalid_input` |
| Empty document | `failed` | `low_quality` |
| No recognised field | `failed` | `extraction_failed` |

## Known limitations

- **Form:** only the field locations listed in `FIELD_SPECS` are read. Both repository layouts are supported (`data/sample-claim/claim.json` and `data/synthetic-dataset/claims.json`). Policy coverage and deductible are left to the policy owner.
- **Document:** reads only `Label: value` lines in French or English. Tables, multi-line values and free-form prose are not parsed. Repair items and language detection are not extracted yet.
- **Document amounts:** a pre-tax total (HT, subtotal) is never reported as the repair amount. When totals of the same priority disagree, no amount is emitted and the result is `partial`. A bare number without a currency marker is ignored.
- **Ambiguous dates:** `DD/MM/YYYY` is assumed (European convention). US `MM/DD/YYYY` dates would be misread.
- **PDF:** real PDF files are refused with `extraction_failed`. PDF text extraction (PyMuPDF) and OCR (Tesseract) are planned and need a shared dependency change.
- **Confidence:** values are fixed per rule (1.0 for form fields, 0.95 for labelled document values, 0.9 for the document type keyword). They are not calibrated probabilities.
