# Submission checklist

Where the jury finds each item asked for in [SUBMISSION.md](../SUBMISSION.md) and [EVALUATOR_GUIDE.md](../EVALUATOR_GUIDE.md), and how to check it. Team bigote's (Alae Azzaoui, Labib Layachi), advanced level.

Image workstream: training metrics in [results/README.md](../results/README.md#damage-model-yolov8s-seg-on-vehide), real-photo check in [results/image-real-photos.md](../results/image-real-photos.md). The weights file is shared out of band ([models/README.md](../models/README.md)).

## Deliverables (SUBMISSION.md)

| Item | Where | How to check |
|---|---|---|
| Readable repository with install instructions | [README.md](../README.md) (quick start), [docs/development.md](development.md), one `README.md` per folder | follow the quick start on a clean machine |
| Prototype runs on at least one full claim | `python -m vericlaim.orchestrator` (4 cases + sample claim), API and web UI | `results/reference-decisions.json`; UI: Dossiers → "Lancer l'analyse" |
| EvidenceStore schema or contract | [contracts/evidence-store.schema.json](../contracts/evidence-store.schema.json); every store is checked against it (`assert_conforms`) | `GET /claims/CLM-SYN-001/evidence-store`; `tests/test_schemas.py` |
| At least one decision with verifiable citations | [results/example-decision.json](../results/example-decision.json) (CLM-SYN-001, C-01 + C-05, 1 550 EUR) | UI "Décision" tab: hover each evidence chip; citation validator in `agents/citations.py` |
| Fraud score and explanation of the signals | `agents/fraud.py` (weighted signals, noisy-OR, thresholds 0.3 / 0.6); each signal cites its evidences | CLM-SYN-003 in the UI, "Fraude & cohérence" tab |
| Error or human-review case | CLM-SYN-002 (no estimate → `human_review`, C-03); [docs/error-states.md](error-states.md) | UI: run 002; submit a claim without a file (`invalid_input`) |
| Evaluation with protocol and numbers | [docs/evaluation-protocol.md](evaluation-protocol.md), [results/README.md](../results/README.md), frozen blind run in [results/blind/](../results/blind/README.md) | `python -m vericlaim.evaluation all`; UI "Évaluation" |
| Limits, cost, latency and risks | [docs/limitations.md](limitations.md); latency and cost per step in every trace; p50 / p95 in the reports | UI "Trace" tab; `results/eval-*.md` |
| 5–8 minute presentation | slides: [docs/presentation/](presentation/VeriClaim%20HackShield%202026%20defense.pdf); script: [docs/demo-script.md](demo-script.md) | rehearse with the timer |
| PDF report (organizers' email) | [docs/report/vericlaim-report.pdf](report/vericlaim-report.pdf) | the 13 requested sections, team table first |
| No personal data or secrets | `.env` is git-ignored, only `.env.example` is versioned; synthetic data only; no local path in API responses (tested) | `git ls-files \| Select-String "\.env$"` returns nothing |

## Information the evaluator asks for before the defense

| Question | Answer |
|---|---|
| Repository and install | this repository; [README.md](../README.md) quick start (conda env `vericlaim`, Python 3.11; Node.js 20.19+ or 22+ for the UI) |
| Launch command / URL | `uvicorn vericlaim.api.main:app` → http://127.0.0.1:8000/docs; `npm run dev` in `frontend/` → http://localhost:5173 |
| Models and external services | LLM via OpenRouter (`openrouter/openai/gpt-4o-mini` by default, optional: `LLM_ENABLED=false` runs fully deterministic); BM25 + optional bge-small / bge-reranker (local); YOLOv8s-seg trained on VehiDE (local; mask mAP50 0.42; weights shared out of band, see [models/README.md](../models/README.md)). No other service |
| Test set and numbers | hidden split, 40 generated cases, seed never used in development: decision 100 %, route 100 %, exact match **92.5 % (blind)**, fraud F1 1.00, valid citations 100 %, 0 unsafe payments (rules mode). LLM arbiter on the 4 reference cases: decision and route 100 %, exact match 25 % (fewer clauses cited), 0 unsafe payments, 0.0012 USD per claim ([results/eval-reference-llm.md](../results/eval-reference-llm.md)) |
| Known limits and estimated cost | [docs/limitations.md](limitations.md); rules mode costs 0 USD; LLM mode: up to 3 calls per claim (document reading, arbiter, letter; more if a citation is regenerated), cost recorded per claim in the trace |

## Common test sequence (EVALUATOR_GUIDE.md)

| Case | Expected | VeriClaim |
|---|---|---|
| CLM-SYN-001 | automatic acceptance, C-01 + C-05, low risk | covered, `automatic`, 1 550 EUR (1 850 − 300), C-01 + C-05, low |
| CLM-SYN-002 | no invented conclusion, human review, C-03 | undetermined, `human_review`, C-03, risk unknown (no estimate to cross-check) |
| CLM-SYN-003 | contradictions flagged, fraud review, C-04 | undetermined, `fraud_review`, C-01 + C-04, high |
| CLM-SYN-004 | coverage refused, C-02, low risk | not covered, `automatic`, C-02, low |

Perturbed tests (remove a file, change a date, unreadable file): covered by the generated splits (`missing_estimate`, `predated_estimate`, `unreadable_estimate`…) and can be shown live from the "Nouveau dossier" screen. See [docs/demo-script.md](demo-script.md).

## Traceability check (5 steps of the guide)

1. Cited `evidence_id`s: `decision.statements[].evidence_ids` (UI chips).
2. They exist in the EvidenceStore: enforced by the citation validator; an unknown id triggers a regeneration, then `citation_invalid` → human review.
3. The evidence text supports the conclusion: hover the chip ("Preuve survolée" panel).
4. The arbiter never saw the raw files: its prompt is built from the EvidenceStore only (no paths, no raw text; tested in `tests/test_agents_decision.py`).
5. The cited clauses exist in the contract: each clause id must match an `ev-contract-c-0x` evidence retrieved from `auto-policy-synthetic.md`.

## Final checks before handing in

- [x] `cd backend; pytest` → all pass; `ruff check .` and `ruff format --check .` clean
- [x] `cd frontend; npm test; npm run build` → pass
- [x] `python -m vericlaim.evaluation all` reproduces `results/` (rules mode is deterministic; checked from a clean copy of the tracked files)
- [x] YOLO training metrics in `results/` (`yolo-vehide-summary.json`, notebook in `notebooks/`)
- [x] Adversarial tests: `python -m vericlaim.evaluation adversarial` (48 claims, 72 checks: injection, out-of-domain, fairness; 0 unsafe payments after the D60 fix)
- [x] Real photos checked: `python -m vericlaim.evaluation.photos` (11 photos: 8 correct, 0 missed, 0 false alarm, 3 rejected as low quality)
- [ ] YOLO weights copied to `models/` on the demo machine
- [x] no `.env`, key or personal data tracked (only fake test keys; plates and stickers blurred)
- [ ] `.env` of the demo machine: `LLM_ENABLED=false`, `RAG_USE_DENSE=false`
- [ ] presentation rehearsed under 8 minutes
