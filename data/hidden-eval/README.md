# Hidden evaluation split (synthetic, frozen)

Generated once by `python -m eval.generate_hidden` (seed 2026) and never used to tune the rules.
See `docs/eval-protocol.md`. `tests/test_eval.py` checks that these files match the generator.

- `claims.json`: 70 claims in format B (same shape as `data/synthetic-dataset/claims.json`)
- `policies.json`: one policy per claim (`POL-HID-NNN`)
- `expected.json`: the label written by each scenario template (decision, route, fraud risk,
  required citations, eligible amount), plus extraction ground truth for the repair estimate
- `attachments/`: generated repair estimates (`.txt`, four layouts) and SVG illustrations

All content is fictitious: no real person, vehicle, licence plate or address.
