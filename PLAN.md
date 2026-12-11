# PLAN.md — VeriClaim, 24 h max, aim to finish at hour 16

Uses the **accepted decisions** in `docs/decisions/DECISIONS.md` (Streamlit UI, L3 LLM, I4 image, F1+F2 fraud, O1 split).
If a decision changes, update this table first.
Status: `todo` · `doing` · `review` · `done`. A task is `done` only after its check passes and the teammate approves the PR.

## Split (O1, by layer)
- **Zineb, core and product:** Kaggle fraud tabular model (ZM4b), contracts, intake, form/contract agents, EvidenceStore, auditor, blind arbiter, citation validator, pipeline, CLI, Streamlit, letter/LLM, README and report.
- **Mohamed, specialists, ML and measurement:** document agent, image agent + Kaggle VehiDE model, fraud aggregator (rules), perturbations, hidden split, metrics.

## Timeline
| Hour | Zineb | Mohamed | Sync |
|---|---|---|---|
| 0–1 | Z0, Z1 | M0 (Kaggle VehiDE notebook, independent) | **H1: both approve CONTRACTS.md** |
| 1–6 | Z2–Z6 | M1, M2, M4a | **H6: the 4 cases run end-to-end** |
| 6–12 | Z7–Z9, ZM3b + ZM4b (Kaggle) | M3, M5, M6 | H9: rebase + integration run; **H10: joint model review** (compare metrics JSONs, choose, log in DECISIONS.md) |
| 12–16 | Z10, demo | M7 metrics + figures for the report | **H12: feature freeze**; H16: final PR |

## Tasks
| ID | Owner | Task | Depends | Done-check |
|---|---|---|---|---|
| Z0 | Zineb | Fork, invite Mohamed, `team-impact-makers` branch, copy team kit, `.gitignore` += `data/vehide/*`, `.env.example` += `LLM_BASE_URL` | — | Mohamed can push a branch |
| Z1 | Zineb | `pyproject.toml`, `vericlaim/models.py`, schema validation, `tests/test_models.py` | Z0 | `expected-evidence-store.json` validates; both formats parse |
| Z2 | Zineb | `intake.py` (A + B, policy lookup, file checks → `invalid_input`/`low_quality`, reject attachment paths outside `data/`) | Z1 | tests: 4 claims + sample claim + missing file |
| Z3 | Zineb | `agents/form.py`, `agents/contract.py` (clauses split + BM25) | Z1 | ev-* IDs match CONTRACTS |
| Z4 | Zineb | `evidence.py`, `audit.py` | Z1 | 003 flagged inconsistent, 001 consistent |
| Z5 | Zineb | `arbiter.py` (precedence C-02 > C-03 > C-04 > C-01/C-05) + `citations.py` | Z4, M4a | blind test: arbiter runs with attachments deleted; fake ID rejected |
| Z6 | Zineb | `pipeline.py` + `cli.py` + `results/example-decision.json`, `tests/test_cases.py` | Z2–Z5, M1, M2 | **4 expected outcomes pass** |
| Z7 | Zineb | Streamlit portal: claim → evidence → decision → citations → signals → approve/override | Z6 | demo of 001, 003 and one degraded case |
| Z8 | Zineb | `letter.py` with LLM (GitHub Models / Azure) behind the validator, regeneration counter, rule-based fallback | Z6 | invalid citation → regenerate → `needs_human_review` |
| Z9 | Zineb | Optional L4 LLM arbiter flag (only if Z6 is green at hour 10) | Z8 | same tests pass with the flag |
| Z10 | Zineb | README (install, run, choices, ethics, limits, cost, latency, licences) + slides | all | a fresh clone runs following the README |
| M0 | Mohamed | Kaggle: attach VehiDE, inspect the VIA annotations, save ONE shared split file `vehide_split.json` (train/val/test, fixed seed) used by every notebook | — | notebook prints class list + split sizes; split file shared with Zineb |
| M1 | Mohamed | `agents/document.py` (.txt + .pdf, reference/zone/amount/date, `extraction_failed`) | Z1 | ev-pdf-* for DEV-001; corrupt file → `extraction_failed` |
| M2 | Mohamed | `agents/image.py` backend `svg` (zone + severity from the SVG) | Z1 | left = moderate door, front/rear = none |
| M3 | Mohamed | VehiDE CLIP zero-shot on Kaggle (I2) with the shared split → metrics JSON + `image.py` backend for the winning model after H10 | M0, M2 | accuracy on the test split in `results/clip_metrics.json` |
| M4a | Mohamed | `fraud.py` rules with named signals + `fraud_weights.yaml` | Z1 | 003 high, 001/004 low, 002 unknown |
| ZM3b | Zineb | YOLOv8 fine-tune on VehiDE in `notebooks/vehide_yolo.ipynb` in parallel with Mohamed's CLIP run (own account, same `vehide_split.json`, same eval code); tune on val only, test scored once | M0 | `results/yolo_metrics.json` |
| ZM4b | Zineb | Kaggle GBM on FraudFound_P **without protected attributes**, SHAP, per-group FPR audit | — (attach FraudFound_P in her own notebook) | `results/fraud_tabular_metrics.json` |
| M5 | Mohamed | `eval/perturb.py` + `tests/test_perturbations.py` | Z6 | each perturbation gives a usable state + explanation |
| M6 | Mohamed | `eval/hidden_split.py` (seeded, ≥ 30 synthetic claims, never used for tuning) | Z1 | labels file + generator seed documented |
| M7 | Mohamed | `eval/metrics.py`: accuracy, routing precision, human-review rate, invalid citations (= 0), per-agent failures, mean/p95 latency, €/claim | Z6, M5, M6 | `results/metrics.json` + table for the report |

## Compute
- Laptops: pipeline, tests and UI (CPU only).
- Kaggle Notebooks with **GPU T4** (accelerator "GPU T4 x2"; turn Internet on for pip installs), **one notebook per person on their own account** (GPU quota is per account, so the team gets double):
  - Mohamed: `notebooks/vehide_image.ipynb` (M0, M3).
  - Zineb: `notebooks/fraud_tabular.ipynb` (ZM4b, CPU is enough) and `notebooks/vehide_yolo.ipynb` (ZM3b, T4).
  - Share notebooks with each other (Share → Add collaborator → Can edit) to read code and results; never run the same notebook at the same time. Budget the weekly GPU quota: Mohamed's T4 for CLIP, Zineb's T4 for YOLOv8. Commit the notebook and its small metric JSONs only, never the data or the weights.
- Azure for Students: hosted LLM for Z8 only if GitHub Models is not enough. No GPU VMs.

## Parallel training rules (both accounts)
- Same test split for everyone: `vehide_split.json` from M0. Same evaluation code in every notebook.
- Each run writes `results/<model>_metrics.json` (config, epochs, GPU time, scores). Weights stay as Kaggle outputs, never in Git.
- Never edit the same notebook at once; share copies (Share → Add collaborator → Can edit).
- Tune on validation only; score the test split once per final model.
- Joint review at H10: both read the metric files, choose the model together, log the decision and why in `docs/decisions/DECISIONS.md`.
