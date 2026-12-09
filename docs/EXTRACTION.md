# Extraction agents

The extraction agents live in `backend/extractors/`. Each one implements the v1 `ExtractionAgent` protocol from `claimshield.agents`. It receives an `AgentRequest` and returns an `AgentResult`. The agents never change the decision or the fraud score.

| Agent | Module | Input | Evidence `source_type` | Method |
| --- | --- | --- | --- | --- |
| `form` | `extractors/form.py` | Claim form JSON | `form` | `json_parser`, deterministic |
| `document` | `extractors/document.py` | Estimate or invoice, PDF or plain text | `pdf` | `pymupdf` for PDF, `text_parser` for text, deterministic |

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
- `source_ref` is the request `source_ref` with a locator appended: `claim.json#/incident/date` for a JSON pointer, `repair-estimate.txt#line=5` for a text line, `repair-estimate.pdf#page=2` for a PDF page.
- Document observations carry `source_text` (the original line) and `line`, plus `page` for PDFs. The UI uses them to highlight the source.
- Dates are normalized to `YYYY-MM-DD`. When normalization changes a value, the original is kept in `source_text`.
- Form observations say "declares". They record what the claimant stated, not verified facts.

## Status and errors

| Situation | Status | Error code |
| --- | --- | --- |
| All recognised fields valid | `success` | none |
| Some fields valid, some invalid or ambiguous | `partial` | `invalid_input` (form), `extraction_failed` (document) |
| Attachment not found | `failed` | `missing_document` |
| Unreadable JSON, binary data or wrong modality | `failed` | `invalid_input` |
| Corrupt, encrypted or over 50-page PDF | `failed` | `invalid_input` |
| Empty document or PDF without a text layer (scan) | `failed` | `low_quality` |
| No recognised field | `failed` | `extraction_failed` |

## Known limitations

- **Form:** only the field locations listed in `FIELD_SPECS` are read. Both repository layouts are supported (`data/sample-claim/claim.json` and `data/synthetic-dataset/claims.json`). Policy coverage and deductible are left to the policy owner.
- **Document:** reads only `Label: value` lines in French or English. Tables, multi-line values and free-form prose are not parsed. Repair items and language detection are not extracted yet.
- **Document amounts:** a pre-tax total (HT, subtotal) is never reported as the repair amount. When totals of the same priority disagree, no amount is emitted and the result is `partial`. A bare number without a currency marker is ignored.
- **Ambiguous dates:** `DD/MM/YYYY` is assumed (European convention). US `MM/DD/YYYY` dates would be misread.
- **PDF:** only the embedded text layer is read. Scanned PDFs return `low_quality` until OCR (Tesseract) is added. The line order follows PyMuPDF's text order, which can differ from the visual layout in multi-column documents.
- **PyMuPDF licence:** PyMuPDF is AGPL-3.0 (or commercial). This is acceptable for the hackathon prototype. A product would need a commercial licence or a permissive alternative such as pypdf.
- **Confidence:** values are fixed per rule (1.0 for form fields, 0.95 for labelled document values, 0.9 for the document type keyword). They are not calibrated probabilities.
