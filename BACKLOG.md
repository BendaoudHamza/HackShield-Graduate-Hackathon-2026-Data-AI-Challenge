# VeriClaim — Unified Master Plan & Backlog (v3)

**Team:** Mohssine & Anouar · **Base branch:** `features/VeriClaim` (`be711d7`) · **Internal target:** Fri 11 Dec 20:00 Casablanca (Deadline: 23:59)

This plan merges the strongest parts of **Mohssine's Roadmap v2** (typed contracts, hardened intake, PyMuPDF + Tesseract OCR, orchestrator, 244 tests, PDF report) and **Anouar's Smart Avance plan** (backdated PDF fixtures, typed citation-support validation, dual blind-isolation test, offline multimodal conflict checks, pre-tuned frozen held-out evaluation, lightweight zero-build UI).

Every choice is anchored directly to the 100-point grading rubric ([EVALUATION.md](EVALUATION.md), [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md), [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md), [SUBMISSION.md](SUBMISSION.md)).

---

## 1. Strategic Decisions & Scope Cuts

### Single Codebase & Stack (100% Offline, Deterministic, €0)
* **Base:** `features/VeriClaim` (`be711d7`). Port `data/team-fixtures/` PDFs and acceptance tests from `team-vericlaim`, regenerate `results/example-decision.json` from the unified pipeline, and retire `team-vericlaim`.
* **Dependencies (`requirements.txt`):** `pydantic`, `jsonschema`, `python-dotenv`, `pymupdf`, `pytesseract`, `rank-bm25`, `numpy`, `pandas`, `matplotlib`, `fastapi`, `uvicorn`, `pytest`.
* **Workflow:** Short feature branches off `features/VeriClaim`, one owner per file, quick 10-min peer PR review (no blocking report/approval gate).

### Deliberate Cuts (Protecting the 26.5h Clock & Clean-Clone Reliability)
* **Cut React + Vite + TS + Tailwind + Recharts** → replaced by **FastAPI serving a single static `ui/index.html`** (vanilla JS/CSS, zero Node prerequisite on judges' laptops, zero build/CORS overhead, includes a Metrics tab reading `results/metrics.json`).
* **Cut `bge-small` + `sentence-transformers`** → avoids a 1–2 GB PyTorch download just to rank 5 clauses where deterministic rules decide applicability anyway. Use **whole-clause chunking (`## Clause C-xx - Title`) + `rank_bm25`** in memory (report `recall@k`) + deterministic coverage rules.
* **Cut Gemini Flash / LiteLLM & Task 14 LLM prose from the critical path** → eliminates API keys, quota/network failure risk during the live demo, and nondeterminism. *(Optional cached Gemini vision only if all tests + report are green by Fri 11:30.)*
* **Cut stretch bloat:** settlement letter, VehiDE download, `asyncio` parallelism, Langfuse, OpenCV.

---

## 2. Immediate Logic Alignment & Bug Fixes (Before Task 05)

1. **Drop `severity_mismatch` (0.15) and weak keywords (`"overnight"`, `"unknown"`):** The synthetic SVGs (`damage-left-side.svg`, `damage-front-bumper.svg`) contain zone and intact/damaged state, not severity. Replace with observable **`damage_not_visible` / zone conflict** (keeping visibility distinct from damage). `CLM-SYN-003` still hits **`0.65` (`high`, ≥ 0.60)** purely from hard contradictions: `estimate_before_incident` (`0.35`) + `amount_mismatch` (`0.30`).
2. **Freeze ONE routing rule for a single backdated estimate:** A reliable estimate dated before the incident is a **material `C-04` contradiction → `fraud_review`** (even at `medium` score `0.35`). Tests, arbiter, and demo follow this single rule.
3. **Lock adjudicator precedence (first match wins):**
   1. `invalid_input` or provisional store (`is_provisional(store)`) → reject / stop (never decide on placeholder `0.0`).
   2. Exclusion applies (`C-02`) → `not_covered`, `automatic`, `fraud_risk = low` (`CLM-SYN-004` short-circuit; preserve estimate anomalies in `consistency.issues`).
   3. Incident outside policy dates → `not_covered`, `automatic`, cite `C-01`.
   4. Missing required evidence (`C-03`) → `undetermined`, `human_review`, `fraud_risk = unknown` (`CLM-SYN-002`; **must stay above fraud** even after the image agent flags the intact bumper).
   5. Fraud `high` (≥ 0.60) OR material inconsistency (`C-04`, incl. backdated estimate) → `undetermined`, `fraud_review`, cite `C-01` + `C-04` (`CLM-SYN-003`, backdated `001`), never accuse of fraud.
   6. Fraud `medium`, `ambiguous` consistency, or key-evidence confidence `< 0.70` (incl. low-confidence OCR) → `undetermined`, `human_review`.
   7. Otherwise → `covered`, `automatic`, `eligible_amount_eur = max(0, estimate - deductible)`, cite `C-01` + `C-05` + evidence IDs (`CLM-SYN-001` → `1,550 EUR`).
4. **4 quick patches on `features/VeriClaim` (`be711d7`):**
   * `vericlaim/agents/estimate.py` (`parse_amount`): fix `1,850.00` misparsing as `1.85` by checking which separator comes last (`rfind(",") > rfind(".")`).
   * `vericlaim/agents/document.py` (`_extract_pdf`): preserve `#page=N` per extracted field on multi-page PDFs.
   * `vericlaim/pipeline/__main__.py`: add `--allowed-root` CLI option so held-out splits / demo temp files outside `data/` don't fail as `unsafe_path`.
   * `vericlaim/pipeline/output.py`: write decision + run log cleanly per run (and clear stale `decision.json` on failed/degraded reruns) so an older payout can never linger.

---

## 3. Completed Foundation (`features/VeriClaim`)

- [x] **Task 01:** Shared Pydantic v2 contracts (`vericlaim/models/`), official JSON Schema + Pydantic dual validator (`vericlaim/validation.py`), `docs/contracts.md`.
- [x] **Task 02:** Claim intake & validation (`vericlaim/intake/` — path safety, magic-byte checks, 4 statuses, both claim JSON shapes).
- [x] **Task 03 & 03.1:** Form/policy agent + Document agent (`.txt`/PyMuPDF + Tesseract OCR fallback with confidence propagation).
- [x] **Task 04:** Deterministic orchestrator (`vericlaim/pipeline/`) with step timings, `image_extractor` hook, provisional blocks, atomic `runs/` persistence. (244 tests passing.)

---

## 4. Phase A — MUST SHIP: Core End-to-End Pipeline (Thu 17:30 → Fri 01:00)

*Target: 25 pts Functioning + 15 pts Fraud/Decision + 10 pts Traceability.*

### Joint Kickoff (Thu 17:30–18:15)
- [ ] **Sync & Freeze Interfaces (Both):** Push `be711d7`, port `data/team-fixtures/` (`repair-estimate.pdf` Nov 18, `repair-estimate-backdated.pdf` Nov 16), patch the 4 quick bugs above, freeze `ev-image-*` / `ev-contract-c-0x` IDs and structured explanation format `{statement, kind, cites[]}`. Confirm official submission branch (`BRANCH_89`?) and deadline with organizers.

### Parallel Core Build (Thu 18:15–23:00)
- [ ] **Task 05 — Contract BM25 + Coverage Rules (Mohssine, `vericlaim/rag/`, `vericlaim/coverage.py`):**
  * Parse `data/synthetic-dataset/contracts/auto-policy-synthetic.md` into whole clauses (`## Clause C-xx - Title`).
  * In-memory `rank_bm25` retrieval with `recall@k` metric.
  * Deterministic coverage rules deriving policy active period from `ev-policy-effective-from`/`-to`, guarantee coverage, `C-02` exclusion, `C-05` deductible; emit `ev-contract-c-0x` into store and populate `CoverageResult`.
- [ ] **Task 07 — Consistency Auditor (Anouar, `vericlaim/consistency.py`):**
  * Pure function `audit_consistency(store: EvidenceStore) -> ConsistencyResult`.
  * Cross-check dates (estimate vs incident), amounts (declared vs estimate), zones/type, policy deductible mismatch, and missing items.
  * Every `ConsistencyIssue` cites **both conflicting `evidence_id`s**. Preserve `004` estimate anomalies in the trace.
- [ ] **Task 06 — Blind Adjudicator + Typed Citation Validator (Mohssine, `vericlaim/adjudicator.py`):**
  * Pure function `adjudicate(store: EvidenceStore) -> Decision` (zero file I/O imports; refuses `is_provisional(store)`).
  * Precedence rules 1–7 above.
  * Structured explanation `{statement, kind, cites[]}` with **typed support validation** (`amount` must cite estimate amount + deductible + `C-05`; `chronology` must cite both dates + `C-04`; `exclusion` must cite incident type + `C-02`).
  * Reject both **fabricated IDs** (`ev-fake-999`) AND **real but irrelevant IDs** → persist `decision.rejected.json` with `error_state: citation_invalid`.
  * **Dual blind tests:** (1) attachments directory removed/unavailable, and (2) monkeypatched `open` / `Path.read_*` raising during adjudication.
- [ ] **Task 08 — Fraud Aggregator (Anouar, `vericlaim/fraud.py`):**
  * Pure function `score_fraud(store: EvidenceStore, consistency: ConsistencyResult, coverage: CoverageResult) -> FraudResult`.
  * Weighted observable signals (`estimate_before_incident` 0.35, `amount_mismatch` 0.30, `damage_not_visible` / zone mismatch 0.15, `recent_policy` 0.10, `late_declaration` 0.10), each citing both `evidence_id`s; wording always *"signal"*, never *"fraudulent"* (`C-04`).
  * Bands: `low < 0.30 ≤ medium < 0.60 ≤ high`; both traps tested (`002` → `unknown`, `004` → `low`).
- [ ] **Held-Out Split Freeze (Anouar, Thu 22:00–23:00 — BEFORE Integration/Tuning):**
  * Generate **30–35 genuinely distinct, independently labeled synthetic cases** (clean covered, exclusions, missing/corrupt/scanned PDFs, image swaps, backdates, benign minor discrepancies, and **2–3 intentional false positives / boundary cases**).
  * Commit manifest + labels + SHA-256 hash **before** running the evaluator or tuning thresholds (git timestamp proves zero data leakage).

### Core Integration Milestone (Thu 23:00 → Fri 01:00 — Both)
- [ ] **Task 09 — End-to-End Integration & Tag `v0.1-core`:**
  * Wire full pipeline in `Orchestrator` (`analysis_complete = True`, real `fraud` and `consistency` blocks, validated `Decision`).
  * Parametrized `pytest` suite passes **4/4** official claims against [expected-results.json](data/synthetic-dataset/expected-results.json) + normal vs backdated PDF swap + corrupt PDF + dual blind test + both invalid-citation rejections.
  * Regenerate [results/example-decision.json](results/example-decision.json) from the real pipeline. Tag `v0.1-core` and push.

---

## 5. Phase B — WIN MULTIPLIERS: Multimodal, Eval & Portal (Fri 08:00 → 13:00)

*Target: 20 pts Multimodal + 15 pts Evaluation + 5 pts Presentation.*

- [ ] **Perturbation & Arbitrary-Run CLI (Mohssine, Fri 08:00–09:30):**
  * `python -m vericlaim.pipeline <any claims.json> --policies <...> --allowed-root <...>` (zero `claim_id` branching).
  * `python -m vericlaim perturb <claim> --drop estimate|photo --shift-date +8d --corrupt estimate --swap-estimate backdated --swap-image front-bumper --inject-fake-citation` printing named `ARCHITECTURE.md` error states while preserving extracted evidence.
- [ ] **Task 12 — Two-Level Offline Image Agent (Anouar, Fri 08:00–09:30, `vericlaim/agents/image.py`):**
  * **Level A:** Parse SVG `<title>`/`<desc>` → labeled `method: svg_metadata`.
  * **Level B:** Rasterize SVG with PyMuPDF → NumPy red-marker detector + Tesseract pixel check (verified with `<title>`/`<desc>` stripped) → labeled `method: synthetic_pixel_marker`, reporting A/B agreement rate. Unsupported real photos without vision LLM emit `status: skipped` and route to human review.
  * Plug into `Orchestrator.image_extractor`, add image-swap conflict test, and **re-verify `CLM-SYN-002` & `CLM-SYN-004`**.
- [ ] **Task 10 — Thin FastAPI Backend (Mohssine, Fri 09:30–11:30, `vericlaim/api/`):**
  * Endpoints: `GET /claims`, `GET /claims/{id}`, `POST /claims/{id}/review` (Confirm / Override / Request Document + mandatory reason → `runs/<id>/review.json`), `POST /claims/{id}/perturb` (backdated PDF / image swap / corrupt PDF / fake citation), `GET /metrics`, `GET /health`.
- [ ] **Task 13 — Out-of-Sample Evaluation & Charts (Anouar, Fri 09:30–11:30, `vericlaim/eval/`):**
  * `python -m vericlaim.eval` runs dev (4 cases) and frozen held-out (30–35 cases) separately, plus an **ablation run with vs without image checks**.
  * Outputs `results/metrics.json` + matplotlib PNG charts: decision/routing accuracy, human-review rate, **0% invalid citations**, retrieval `recall@k`, extraction accuracy (incl. OCR), fraud-review P/R/F1, confusion matrix, **threshold sweep table (0.30 → 0.70 justifying 0.60)**, named FP/FN analysis, per-stage failure rate, latency p50/p95, and €0 API cost (separate from local compute).
- [ ] **Task 11 — Single-File Review & Metrics Portal (Mohssine, Fri 11:30–13:00, `vericlaim/api/ui/index.html`):**
  * Static HTML/JS served directly by FastAPI (zero Node/build).
  * Claim list with status/route badges, EvidenceStore detail with **clickable citations** jumping to form field / PDF `#page=N` / SVG / clause text, 1-click **Backdated PDF** & **Image Swap** buttons, **Human Review form**, `citation_invalid` red rejection banner, and **Metrics tab** rendered from `results/metrics.json`.
- [ ] **Modality Conflict Matrix & FP/FN Notes (Anouar, Fri 11:30–13:00):**
  * Document modality pair × check × conflict rule × missing-modality rule table + qualitative FP/FN discussion for README & PDF report.

---

## 6. Phase C — Feature Freeze, Docs, PDF Report & Rehearsal (Fri 13:00 → 20:00)

*Target: 10 pts Code & Docs + flawless 5 pts Presentation.*

- [ ] **13:00 Hard Feature Freeze** (bug fixes only).
- [ ] **README & Defense Prep (Mohssine, 13:00–16:00):** Prerequisites (Python 3.11, Tesseract + `fra`), 1-command run instructions, schema link, Modality Conflict Matrix, tech choices & deliberate exclusions, limits/latency/cost, and verbatim answers to all 5 [SUBMISSION.md](SUBMISSION.md) defense questions.
- [ ] **PDF Report & 2 Demo Slides (Anouar, 13:00–16:00):** Markdown → PDF report with every table/chart generated directly from `results/metrics.json` (0% drift with code), datasets & licenses, protocol (dev vs frozen held-out), FP/FN discussion, limits. Plus 2 concise slides: **Numbers** and **Honest Limits**.
- [ ] **Clean-Clone Verification & Rehearsal (Both, 16:00–18:30):** Fresh clone on the other laptop with no `.env` and **networking disabled**; secret/PII scan across git history; 2 timed 6.5-minute live demo rehearsals.
- [ ] **Final Submission (Both, 18:30–20:00):** Merge into confirmed `BRANCH_<Squad>`, push, verify all deliverables on GitHub. **20:00–23:59 = contingency reserve.**

> **Slip fallback (if behind at Fri 01:00):** Drop Level B pixel red-marker detection first (keep labeled SVG metadata), then drop the browser UI (keep CLI + `review.json` + HTML metrics summary). **Never cut:** 4/4 core, `perturb` CLI, double citation-rejection test, frozen held-out evaluation, or PDF report.

---

## 7. Demo Script (6 min 30 sec)

1. **0:00–0:40 — Architecture & Blind Boundary:** *"Code coordinates, specialists extract, a blind arbiter decides strictly from the EvidenceStore."*
2. **0:40–1:45 — `CLM-SYN-001` (Normal):** Run live → show form, PDF `#page=1`, image (metadata + pixel check) → `EvidenceStore` → `covered`, `automatic`, **1,550 EUR** (`1,850 − 300`), `C-01` & `C-05`. Click a citation to inspect its source.
3. **1:45–2:45 — Two Live Controlled Swaps:**
   * Swap PDF only (Nov 18 → Nov 16 across Nov 17 incident) → `fraud_review`, both date IDs + `C-04` (*"signal, not accusation"*). Save a human review action with reason → `review.json`.
   * Restore normal PDF, swap photo only (intact front bumper) → cross-modal conflict citing both IDs.
4. **2:45–3:45 — Official Edge Cases + Corrupt File:** Flash `002` (`human_review`, `unknown`, `C-03`), `003` (`fraud_review`, `0.65 high`, date + amount conflicts, `C-01` + `C-04`), `004` (`not_covered`, `automatic`, `C-02`, `low` risk, estimate anomaly preserved). Run `perturb --corrupt estimate` → `extraction_failed`, form/policy facts retained, safe routing.
5. **3:45–4:45 — Traceability & Blindness Proof:** Inject both a fabricated ID and an irrelevant real ID → visibly rejected as `citation_invalid` (`decision.rejected.json`, UI banner). Run blind test with `open` patched & attachments removed → identical decision.
6. **4:45–6:30 — Numbers & Limits (2 Slides):** Dev 4/4; Frozen Held-Out (show pre-tuning commit SHA): decision/routing accuracy, **0% invalid citations**, fraud P/R/F1 + confusion matrix + threshold sweep + 2 explained false positives, image ablation delta, per-stage failures, p50/p95 latency, €0 offline cost, and honest limits.
