# Frozen synthetic held-out split

This split contains 32 hand-authored synthetic auto claims and 12 synthetic policies. All
identifiers, incident descriptions, repair documents, and vehicle illustrations originate in
`scripts/make_heldout.py` and contain zero personal data. The split shares no claim IDs,
policy IDs, or attachments with public development claims `CLM-SYN-001` through `CLM-SYN-004`
or sample claim `CLM-DEMO-001`.

| Claims | Category | Count |
| --- | --- | ---: |
| 001–008 | Clean covered | 8 |
| 009–012 | Coverage exclusions | 4 |
| 013–018 | Missing or degraded evidence and document perturbations | 6 |
| 019–025 | Material fraud-review signals | 7 |
| 026–029 | Image and document agreement or conflict | 4 |
| 030–032 | Benign signals and decision boundaries | 3 |

`claims.json` and `policies.json` are pipeline inputs. `labels.json` records expectations
set from the fixture facts and repository policy rules before running the decision evaluator.
Keep these cases out of tuning. `expected_error_states` records intake and extraction errors.
The decision route records review requirements. `needs_fraud_review` identifies cases that
should be referred for investigation.

`expected_extraction` records the first stated amount, ISO estimate date, and ordered repair
zones for readable estimates. `CLM-HOLD-022` also contains a conflicting second total of
4980 EUR that should survive as separate evidence. `CLM-HOLD-018` assumes successful OCR in
its main label. With OCR unavailable, it should yield `extraction_failed` and route to
`undetermined / human_review / unknown` with `C-03` and a null eligible amount. The scan is
English and can be read with Tesseract's `eng` language pack.

Run these commands from the repository root with the project's virtual environment active.
The checked-in PDFs were generated with PyMuPDF 1.28.2. Use that version for byte-level
reproduction. The manifest covers all generated files except the manifest itself.

```sh
python scripts/make_heldout.py --output-dir /tmp/vericlaim-heldout
(cd data/heldout && sha256sum -c MANIFEST.sha256)
cmp data/heldout/MANIFEST.sha256 /tmp/vericlaim-heldout/MANIFEST.sha256
```
