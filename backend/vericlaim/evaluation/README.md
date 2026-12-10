# vericlaim.evaluation

> Status: **implemented and tested** (`tests/test_evaluation.py`).

## Purpose

Measure the pipeline on labelled splits, including when a component is down, and write the reports asked by `RESULTS_EXPECTATIONS.md`. Protocol: [docs/evaluation-protocol.md](../../../docs/evaluation-protocol.md).

## Inputs/Outputs

| File | Content |
|---|---|
| `generator.py` | `generate_cases(seed, mix)`, `write_split(cases, folder, seed=…)`, `CaseLabel`, 11 perturbation builders |
| `runner.py` | `evaluate(dataset_dir, pipeline, fault)`, `build_pipeline(settings, fault)`, `outcome_of`, `make_report`, fault injection |
| `metrics.py` | `CaseOutcome` (per case), `compute_metrics` → `EvalMetrics` |
| `report.py` | `render_markdown(report)` |
| `__main__.py` | command line: `generate`, `run`, `all`, `adversarial` |
| `adversarial.py` | injection, out-of-domain and fairness cases (`eval/adversarial/`), two scripted attackers (a document reader and an arbiter that obey the injection), checks → `results/adversarial-tests.{json,md}` |
| `photos.py` | image agent on the labelled real photos of `data/real-photos/` → `results/image-real-photos.{json,md}` (`python -m vericlaim.evaluation.photos`, needs the YOLO weights) |

- **Input**: a split folder (`data/synthetic-dataset`, `eval/dev`, `eval/hidden`).
- **Output**: `results/eval-<split>-<mode>[-<fault>].json` (config, metrics, every case) and `.md` (readable report).

## How it works

1. `load_labels` reads `expected-results.json`. For the kit's file, the amount fixed by the brief (1550 EUR for case 001) is added.
2. Each claim runs through the real `Pipeline`, sequentially, so latency figures are clean.
3. `outcome_of` compares the result with the label: decision, route, risk, required clauses, amount (±0.5 EUR), cited ids that exist in the store, whether each required clause's evidence is cited, regenerations, error states, failed steps, latency, tokens, cost.
4. `compute_metrics` aggregates them:
   - decision, routing and exact-match accuracy;
   - fraud-review precision, recall, F1 and confusion matrices;
   - valid-citation rate;
   - unsafe automatic payments;
   - latency mean, p50 and p95, cost, failures per step, results per perturbation.
5. **Faults**: `document_down` (the document agent raises), `llm_down` (an LLM is configured but every call fails), `image_down` (the image agent raises).

| Metric | Definition |
|---|---|
| exact match | decision, route, required clauses and amount all right |
| valid citations | cited evidence ids that exist in the EvidenceStore / all cited ids |
| clause support | the `ev-contract-c-XX` evidence of each required clause is cited in a statement |
| unsafe payment | `covered` + `automatic` while the label is not `covered` + `automatic` |
| p95 latency | nearest-rank percentile of the end-to-end time per claim |

## Design choices

- **Same pipeline as the API**: no evaluation-specific shortcut, so the numbers describe the delivered system.
- **Fault injection in the harness only**: `unittest.mock.patch` on the pipeline module for the duration of a run; production code has no "test mode".
- **No denominator games**: crashed or undecided cases count as wrong.
- **Commit recorded** from the `.git` files, without running git.

## Error handling

A pipeline exception during evaluation gives an outcome with `crashed = true` and the `crash` error state. Simulated outages are logged at `CRITICAL` only, to keep the console readable.

## How to run/test

```powershell
cd backend
python -m vericlaim.evaluation run --split dev --no-write          # quick check, no file written
python -m vericlaim.evaluation run --split hidden --llm            # with the configured LLM (costs)
python -m vericlaim.evaluation all                                 # all reports in results/
python -m vericlaim.evaluation.photos                              # image agent on the real photos
python -m vericlaim.evaluation adversarial                         # injection, out-of-domain, fairness
pytest tests/test_evaluation.py tests/test_evaluation_adversarial.py -v
```

## Limitations

- Sequential runs: the latency is that of one claim at a time, not under load.
- LLM cost comes from LiteLLM's price table (estimate).
