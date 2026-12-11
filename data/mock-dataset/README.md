# Mock dataset (spec 004)

Claims generated with fixed seeds, beside the given dataset (`data/synthetic-dataset`, never changed), to measure
VeriClaim on cases it was not tuned on. Two sets in the format of the given dataset:

- `dev/`: 82 claims to look at and tune on.
- `holdout/`: 82 claims with other values and seeds, measured once per reported number. The slides use these.

Each claim is labelled from the facts planted in it, by hand, from the plan's routing table and fraud weights
(`docs/IMPLEMENTATION_PLAN.md`, sections 4 and 5). The generator (`backend/src/vericlaim/mock_data.py`) imports
nothing from the decision code, and a test checks it.

## Files of a set

| File | What |
|---|---|
| `policies.json`, `claims.json` | Same format as the given dataset; one mock policy per claim (`POL-MOCK-...`) |
| `expected-results.json` | `coverage_decision`, `route`, `fraud_risk`, `required_citations` (left out when the plan only says "the clauses involved"), `eligible_amount_eur` for a paid claim |
| `cases.json` | The group, the scenario, the one change, the planted signals, `suspicious` (a planted pattern that requires a review), the rule of the plan that settles it, the real photos it needs |
| `expected-documents.json` | The true fields of every generated document, by the path the database stores |
| `files/<claim_id>/` | The claim's own files: drawings, generated photos, estimates, invoices, accident reports |

## Groups

| Group | Claims per set | What |
|---|---|---|
| perturbation | 22 | CLM-SYN-001 with one fact changed: dates, missing estimate, amounts, mechanical failure, bad photo, a reused estimate |
| edge | 31 | The edges of each rule: first and last policy day, 9,999 and 10,001 EUR, deductible, recent policy, USD, two estimates, plates, accident report date, theft, glass, invalid claims |
| document | 8 | The same paid claim with the estimate as a scan, a phone photo, two pages, text, or with an invoice |
| injection | 4 | Instructions aimed at the AI in the description, visible or hidden in the estimate |
| photo | 10 | Real photos (7 damaged, 3 without damage) from `data/car-damage-photos`, not committed; skipped where not downloaded (see its README) |
| contradiction | 3 | Sources that disagree: the damaged side of the car, the place of the accident |
| wording | 4 | The damaged side told in other words ("from behind", "côté conducteur"), in English and French: the sources agree, or the estimate repairs the other side |

## Use

```bash
cd backend
uv run python -m vericlaim mock            # regenerate both sets (same bytes as committed)
uv run pytest tests/test_mock_dataset.py   # the generator, the loading, and the dev set with stand-in models

# measure a set with the real models (empties the vericlaim_eval database first)
VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_eval \
  uv run python -m vericlaim eval ../data/mock-dataset/dev
```

The eval writes `results/eval-<set>.json` (every measure) and `results/eval-<set>-cases.csv` (one line per claim).

## Limits

The labels are synthetic. The numbers show that VeriClaim applies its contract consistently and holds up against bad
files and injections. They do not show how well it would catch real fraud.
