# CONTRACTS.md — interfaces frozen at hour 1 (owner: Zineb, approved by Mohamed)

Python 3.11. Package `vericlaim/`. Pydantic v2. All agents are pure functions of the claim plus their own files.

## Layout and owners
```
vericlaim/
  models.py          Z  ClaimInput, Attachment, Evidence, EvidenceStore, AgentResult, Decision, RunTrace
  intake.py          Z  load_claim(path_or_obj) -> ClaimInput  (formats A and B, policy lookup)  raises IntakeError(state)
  agents/form.py     Z  run(claim, ctx) -> AgentResult        ev-form-*
  agents/contract.py Z  run(claim, ctx) -> AgentResult        ev-contract-* ; load_clauses() -> dict[str, Clause]
  agents/document.py M  run(claim, ctx) -> AgentResult        ev-pdf-*   (.txt and .pdf)
  agents/image.py    M  run(claim, ctx) -> AgentResult        ev-image-* (backend: "svg" | "clip" | "yolo")
  evidence.py        Z  build_store(claim_id, results) -> EvidenceStore ; validate_store(store) (JSON Schema + Pydantic)
  audit.py           Z  audit(store) -> Consistency
  fraud.py           M  score(store) -> Fraud      (named signals, weights in fraud_weights.yaml)
  arbiter.py         Z  decide(store, clauses) -> Decision   # NO file paths, NO ClaimInput: blind
  citations.py       Z  validate(decision, store, clauses) -> list[str]  (empty = valid)
  letter.py          Z  draft_letter(decision, store) -> str  (optional LLM, cites only validated IDs)
  pipeline.py        Z  run_claim(claim) -> RunResult  (fixed DAG, retries, error states, timings)
  cli.py             Z  python -m vericlaim run <claim|dir> [--all] [--out results/]
app/streamlit_app.py Z
eval/perturb.py      M  drop_attachment / shift_date / corrupt_file / inflate_amount (seeded)
eval/hidden_split.py M  synthetic held-out claims + labels (seed fixed, never used for tuning)
eval/metrics.py      M  results/metrics.json
notebooks/vehide_image.ipynb  M   (Kaggle GPU T4; outputs only metrics + small predictions JSON)
notebooks/vehide_yolo.ipynb   Z   (Kaggle GPU T4, Zineb's account; YOLOv8 on the shared split -> results/yolo_metrics.json)
notebooks/fraud_tabular.ipynb Z   (Kaggle, Zineb's account, T4 or CPU; P/R/F1, SHAP, per-group FPR)
tests/               both: each owner tests their own module; tests/test_cases.py (4 cases) = Z, tests/test_perturbations.py = M
```

## Shared types (summary; source of truth = `vericlaim/models.py`)
- `Evidence`: `evidence_id` (`^ev-[a-z0-9-]+$`), `source_type` (`form|image|pdf|audio|contract`), `claim` (str), `confidence` (0–1), `source_ref` (`<file>#<pointer>`), `attributes` (dict).
- `AgentResult`: `agent` (str), `status` (`ok|low_quality|extraction_failed`), `evidences: list[Evidence]`, `errors: list[str]`, `latency_ms`.
- `EvidenceStore`: mirrors `contracts/evidence-store.schema.json` (+ `pipeline_status`, `error_states`).
- `Decision`: `claim_id`, `decision` (`covered|not_covered|undetermined`), `route` (`automatic|human_review|fraud_review`), `fraud_score`, `fraud_risk` (`low|high|unknown`), `fraud_signals`, `eligible_amount_eur`, `citations` (`ev-*` and `C-0X`), `confidence`, `needs_human_review`, `explanation`, `error_states`.

## Evidence ID conventions (both sides must use them)
`ev-form-incident-date`, `ev-form-incident-type`, `ev-form-declared-amount`, `ev-pdf-estimate-amount`, `ev-pdf-estimate-date`, `ev-pdf-estimate-zone`, `ev-image-<file-stem>-damage`, `ev-contract-policy-period`, `ev-contract-coverage`, `ev-contract-deductible`.

## Attribute keys
`incident_date`, `incident_type`, `amount_eur`, `estimate_date`, `zone`, `severity` (`none|minor|moderate|severe`), `coverage`, `deductible_eur`, `effective_from`, `effective_to`.

## Fraud signals (names are an API; the UI and the report show them)
`estimate_before_incident`, `amount_gap_estimate_vs_declared`, `zone_mismatch_description_vs_image`, `severity_mismatch`, `late_declaration`. Missing evidence is **not** a fraud signal.
