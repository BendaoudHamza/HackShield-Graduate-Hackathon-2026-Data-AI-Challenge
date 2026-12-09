# PDF fixtures (decision D-07)

Generated from the kit's quote `data/sample-claim/repair-estimate.txt` by `build_fixtures.py` (deterministic: same
bytes on every run with the same library versions). Synthetic content only.

| File | What it is | Expected pipeline behaviour |
|---|---|---|
| `repair-estimate.pdf` | Text-layer PDF, same lines as the `.txt` | `pdf_text`, same fields as the `.txt` |
| `repair-estimate-scanned.pdf` | Image-only PDF, 200 DPI greyscale, 0.6 deg skew, seeded noise | `pdf_scanned` -> OCR, same fields as the `.txt` |
| `repair-estimate-scanned-lowdpi.pdf` | Same scan at 45 DPI | OCR misses the amount -> `degraded` -> human review (D-15) |
| `repair-estimate-truncated.pdf` | First 60 % of the text-layer PDF | unreadable PDF -> `low_quality` -> human review |

Rebuild: `pip install -e ".[fixtures,ocr]"` then `python data/fixtures/build_fixtures.py`.
Tests: `tests/test_pdf_ocr.py` (OCR tests are skipped without the `ocr` extra).
