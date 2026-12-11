# Plan: 004 Evaluation data

## Modules (backend/src/vericlaim/)

| File | What | Database |
|---|---|---|
| `mock_data.py` | `Scenario` (name, group, start_from, `build(rng) -> MockCase`), the scenario list, the file writers (drawing, dark or small photo, PDF, scan, text), `write_set(name, seed, folder)`, `main` | no |
| `doc_testset.py` | `french_estimate` and `constat` get optional `doc_date`, `incident`, `total_incl_tax`, `zone`, `plate`; left out, the same random draws as today (E11) | no |
| `evaluate.py` | `run_set(folder, models, settings) -> list[CaseResult]`; pure measure functions (`accuracy`, `routes`, `fraud`, `citations`, `documents`, `photos`, `latency`); `write_results` | yes |
| `__main__.py` | `python -m vericlaim mock` and `python -m vericlaim eval <folder> [--without documents|images]` | `eval` only |

`mock_data.py` imports nothing from `arbiter`, `fraud`, `consistency`, `citations` or `orchestrator` (E2): each
scenario writes its expected result by hand, from the plan's table.

## How a case is made

```text
Scenario.build(rng) -> MockCase(claim dict, policy, files {name: bytes}, expected, case info, document truths)
write_set: every scenario 2 or 3 times with its own rng (seed, set, scenario, n) -> files/<claim_id>/..., the 5 json
```

- Claim ids: `CLM-MOCK-D001`... in dev, `CLM-MOCK-H001`... in holdout. Policies: `POL-MOCK-...`, one per claim
  unless the scenario needs a shared one.
- File names follow the portal slots, so the agents treat them as today: `damage_closeup.svg|jpg`,
  `whole_car.jpg`, `repair_estimate.pdf|jpg|txt`, `garage_invoice.pdf`, `constat.pdf`.
- Drawings: the sample's SVG with another zone in `<desc>` ("... sur la portiere arriere droite") and a seeded
  colour and position, so no two have the same bytes (E3).
- Reuse scenarios copy the file of the claim just before them in `claims.json` (loaded first, so "earlier", D4).
- Real photos: `needs: ["F_Crushed_FC_10.jpg"]` in `cases.json`; the path points to `../../car-damage-photos/`.

## The eval

```text
eval <folder>: refuse unless the database name starts with vericlaim_eval -> init_db(reset) -> today = 2026-12-10
  -> load_dataset(folder) -> run_claim each (timed per agent from agent_runs) -> compare (__main__.differences)
  -> measures -> results/eval-<set>.json + eval-<set>-cases.csv + summary on screen
```

- Fraud (E4) uses `build_store(...).fraud.score` from the stored records, not the decision's score.
- Documents: `doc_eval.score_case(truth, extraction)` for every document of `expected-documents.json`.
- Skipped photo cases are listed with the reason, and left out of every rate (E10).
- The result file carries the commit (`git rev-parse HEAD`), the date, the models and the counts.

## Tests

- `test_mock_dataset.py`: same bytes twice (AC2); sizes, groups and no shared bytes (AC3); no decision-code import
  (AC4); every claim loads with the status its case expects (AC5); dev perturbation, edge and injection cases with
  stand-in models (AC6). The stand-in document model reads the generator's own text with fixed patterns: the
  plan's "text estimate reader".
- `test_evaluate.py`: each measure on hand-made results (precision with no automatic case, p95 of one value, a
  skipped case, an F1 with no suspicious case).
- `test_doc_testset.py`: the seed-7 documents unchanged (AC11).
- The real-model eval is a command (AC7), not a pytest test: it takes minutes and needs Ollama.
