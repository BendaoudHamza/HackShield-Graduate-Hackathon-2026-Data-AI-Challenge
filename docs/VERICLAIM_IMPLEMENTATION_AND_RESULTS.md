# VeriClaim — Implementation Summary & Empirical Results

## 1. System Overview & Architectural Boundaries

VeriClaim is a multimodal auto-insurance claims triage and adjudication prototype designed around an auditable **EvidenceStore boundary** (`contracts/evidence-store.schema.json`, JSON Schema Draft 2020-12):

1. **Deterministic Intake & Orchestration (`backend/orchestrator.py`)**
   - Validates mandatory claim fields and confines all attachment paths upfront (rejecting unsupported extensions such as `.gif` and directory traversal with `error_state="invalid_input"`).
   - Dispatches specialist agents concurrently via `asyncio.gather`.
2. **Multimodal Specialists (`backend/agents/`)**
   - **Form Specialist (`form_agent.py`):** Normalizes bilingual EN/FR fields, compound damage zones (`"Front-left fender"` / `"aile avant gauche"` $\to$ `["front", "left_side"]`), classifies damage type with clause-scoped negation handling, and raises `prompt_injection_detected` when the narrative contains instruction patterns. Injection forces human review without letting the injected text change the decision.
   - **Image Specialist (`image_agent.py`):** Deterministic SVG XML parser for starter vector diagrams; OpenCV integrity/size/Laplacian blur gate (`BLUR_THRESHOLD=50.0` $\to$ `low_quality`); PIL 64-bit `dhash` + EXIF check; ONNXRuntime `YOLOv8n` inference (`models/vehide_yolov8n.onnx`) mapping 7 VehiDE damage classes to English labels; escalates 0-detection valid rasters (`confidence=0.30`) to `needs_human_review`.
   - **Document Specialist (`document_agent.py`):** Multilingual FR/EN/AR extractor supporting native UTF-8 `.txt` (`confidence=0.98`), native `.pdf` via `pymupdf` (`confidence=0.95` for $\ge 30$ chars), OpenCV blur gate for scanned PDFs/images (`low_quality`), optional lazy PaddleOCR (`PADDLEOCR_MODELS_DIR`), localized number parsing (`1 850,50`, `1.850,50`, `1850.50`, `1,850.50`), ISO date normalization, full-line zone capture, and unique indexed `ev-pdf-*` IDs across multi-document claims.
   - **Policy Specialist (`policy_agent.py`):** Checks policy registry existence (`policies.json` or inline policy), effective dates (`effective_from`..`effective_to`), damage coverage (`collision_damage` vs. `third_party_liability`), and computes `eligible_amount_eur` after deductible subtraction.
   - **Contract RAG (`contract_rag.py`):** Hybrid retriever combining Ollama `/api/embed` (`embeddinggemma-2:270m` with required prefixes) and `rank-bm25` + token overlap, failing over automatically to offline `bm25_fallback` in `< 3 ms`.
3. **Consistency, Cross-Claim Forensics & Blind Arbiter (`backend/reasoning/`)**
   - **Consistency & Fraud (`consistency_and_fraud.py`):** Evaluates missing `C-03` artifacts, amount divergences ($> 25\%$), estimate-before-incident dates, divergent multi-estimate submissions, zone mismatches, severity discrepancies, and prompt-injection signals (`FRAUD_REVIEW_THRESHOLD = 0.6`).
   - **Cross-Claim `dhash` Detection (`storage.py` + `orchestrator.py`):** Checks SQLite `image_hashes` across prior claims (`max_hamming <= 5`), appending `[duplicate_image_across_claims]` and escalating to `fraud_review`.
   - **Blind Arbiter (`blind_arbiter.py`) & Citation Validator (`citation_validator.py`):** Consumes **only** a schema-validated `EvidenceStore` (enforced by AST tests). Applies low-confidence visual escalation (`confidence < 0.40` $\to$ `human_review`), hardened `source_type == "form"` exclusion logic (immune to `"mechanical failure=false"` injection prose), deterministic 1-line `counterfactual` generation, decision-specific citations, regex scanning of `ev-*` tokens inside generated letters (`citation_invalid` gate), and local Ollama / deterministic template correspondence drafting.
4. **FastAPI Service, SQLite Queue & Zero-Build Workbench (`backend/main.py`, `frontend/`)**
   - SQLite persistence (`claims`, `image_hashes`, `audit_events` in `results/vericlaim.db`), multipart & JSON claim evaluation, path-confined media serving, reviewer triage endpoints, `Offline | Live LLM` UI toggle, interactive EvidenceStore citation chips, SVG YOLO box overlays, and inline SVG metric charts (`frontend/charts.js`).
5. **Centralized Configuration & Launcher (`backend/config.py`, `backend/bootstrap.py`, `run.py`)**
   - Single dynamic env/dotenv configuration with standalone bootstrap (`--pull`, `--seed`) and single-command `python run.py` launcher.

---

## 2. Official 4-Case Regression (`results/eval-report.json`)

Evaluated offline with `--offline` against `data/synthetic-dataset/claims.json` and `data/synthetic-dataset/expected-results.json`:

| Claim ID | Expected Outcome | Expected Route | Actual Decision | Eligible Payout | Fraud Score | Required Clauses | Citations Valid |
|---|---|---|---|---:|---:|---|---|
| `CLM-SYN-001` | `covered` | `automatic` | `covered` | `1550.00 EUR` | `0.05` | `C-01`, `C-05` | `True` (100%) |
| `CLM-SYN-002` | `undetermined` | `human_review` | `human_review` | `null` | `0.10` | `C-03` | `True` (100%) |
| `CLM-SYN-003` | `undetermined` | `fraud_review` | `fraud_review` | `null` | `0.82` | `C-01`, `C-04` | `True` (100%) |
| `CLM-SYN-004` | `not_covered` | `automatic` | `not_covered` | `null` | `0.05` | `C-02` | `True` (100%) |

- **Official Regression Accuracy:** `100.0%` (`4/4` matched, `all_passed: true`)

---

## 3. 38-Case Synthetic Perturbation & Threshold Evaluation (`results/eval-report.json`)

> **Scope note:** This suite tests synthetic perturbations (missing artifacts, blurry/tiny/corrupt images, zero-detection rasters, `.gif` rejection, amount divergences, estimate-before-incident dates, zone mismatches, expired/non-covering/unknown policies, exclusions, prompt injections, and malformed claims) using the real specialists end-to-end. Labels were authored alongside the rules, so 100% here is a regression signal, not evidence of held-out generalization.

| Metric | Value |
|---|---:|
| Cases Evaluated (`n_cases`) | `38` |
| Decision Accuracy | `100.0%` (`1.0`) |
| Automatic Routing Precision | `100.0%` (`1.0`) |
| Human/Fraud Review Escalation Rate | `76.3%` (`0.7632`) |
| False Auto-Payout Rate | **`0.0%`** (`0.0`) |
| Uncited Decision Rate | **`0.0%`** (`0.0`) |
| Citation Validity Rate | **`100.0%`** (`1.0`) |
| Fraud Precision / Recall / F1 | **`1.0` / `1.0` / `1.0`** (`TP=14, FP=0, TN=24, FN=0`) |
| Offline Latency (median / p95 / max) | `≈10–20 ms` / `≈30–55 ms` / `≈0.2–0.35 s` (mean inflated by ONNX cold start; `$0.00` API cost; exact values in `results/eval-report.json`) |

### Score-Only Threshold Sweep (Isolating `fraud.score >= T` Sensitivity)

Asymmetric cost model (`cost_false_covered = 10.0`, `cost_false_denied = 4.0`, `cost_human_review = 1.0`):

| Threshold | Accuracy | Automation Rate | False Auto-Payout Rate | Fraud F1 | Expected Cost |
|---:|---:|---:|---:|---:|---:|
| `0.30` | `92.1%` | `26.3%` | `3.03%` | `0.8966` | `38.0` |
| `0.40` | `81.6%` | `42.1%` | `18.18%` | `0.7273` | `86.0` |
| `0.50` | `68.4%` | `55.3%` | `33.33%` | `0.3529` | `131.0` |
| `0.60` | `65.8%` | `57.9%` | `36.36%` | `0.2500` | `140.0` |
| `0.70` | `65.8%` | `57.9%` | `36.36%` | `0.2500` | `140.0` |
| `0.80` | `65.8%` | `57.9%` | `36.36%` | `0.2500` | `140.0` |

*Key takeaway:* Retaining the `consistency.status == "inconsistent"` guard alongside `fraud.score >= 0.60` (and `< 0.40` visual confidence escalation) keeps Fraud F1 at `1.0` and false auto-payouts at `0.0%`; the score-only sweep alone is not a safe routing policy.

---

## 4. Computer Vision Results (`models/vehide_metrics.json`)

Model: `yolov8n` (`imgsz=640`, exported to ONNX CPU `models/vehide_yolov8n.onnx`), trained on **VehiDE (Apache 2.0)**:

| Metric | Value |
|---|---:|
| `mAP@0.5` | `0.4222` |
| `mAP@0.5:0.95` | `0.2592` |
| Precision | `0.5228` |
| Recall | `0.4230` |

**Per-Class `AP@0.5`:**

| Raw VehiDE Label | Mapped English Class | `AP@0.5` |
|---|---|---:|
| `vo_kinh` | `broken_glass` | `0.7622` |
| `mat_bo_phan` | `missing_part` | `0.6008` |
| `be_den` | `broken_light` | `0.4630` |
| `thung` | `puncture` | `0.4131` |
| `tray_son` | `paint_scratch` | `0.2564` |
| `rach` | `tear_crack` | `0.2450` |
| `mop_lom` | `dent` | `0.2150` |

---

## 5. Bilingual Contract RAG Benchmark (`results/rag-benchmark.json`)

Evaluated across **12 bilingual (EN + FR)** queries targeting clauses `C-01`..`C-05` in `data/synthetic-dataset/contracts/auto-policy-synthetic.md` (with `OLLAMA_NUM_GPU=0` for local Ollama embedders):

| Retriever | Status | Recall@1 | Recall@2 | Recall@3 | MRR | Avg Latency |
|---|---|---:|---:|---:|---:|---:|
| **`embeddinggemma-2:270m`** | `ok` | **`1.0000`** | **`1.0000`** | **`1.0000`** | **`1.0000`** | `2,185.09 ms` |
| `nomic-embed-text:latest` | `ok` | `0.7500` | `0.9167` | `0.9167` | `0.8542` | `1,388.68 ms` |
| `lexical_bm25` (offline fallback) | `ok` | `0.6667` | `0.7500` | `0.9167` | `0.7847` | `2.33 ms` |

*Key takeaway:* Dense `embeddinggemma-2:270m` resolves all cross-lingual FR-to-EN semantic queries (`Recall@1 = 1.0`), whereas offline `lexical_bm25` executes in `2.33 ms` with strong `Recall@3 = 0.9167` fallback resilience. Dense latencies come from a single local Ollama run and are hardware-specific; only the lexical row is reproducible offline.

---

## 6. Live Local LLM Benchmark (`results/llm-benchmark.json`)

Evaluated with `think=false`, `temperature=0.0`, `num_predict=220`, `OLLAMA_NUM_GPU=0`, compact cited-facts prompt (~180 tokens vs. ~1,549 raw `EvidenceStore` tokens), 1 warmup + 2 timed runs each on `CLM-SYN-001` (`covered`) and `CLM-SYN-003` (`fraud_review`):

| Model | `CLM-SYN-001` Avg | `CLM-SYN-003` Avg | Overall Avg (Min–Max) | Letter Source | Citations Valid |
|---|---:|---:|---:|---|---|
| **`qwen3.5:2b`** | **`13,090.35 ms`** | **`15,355.52 ms`** | **`14,222.93 ms`** (`13,020`–`15,701`) | `ollama_llm:qwen3.5:2b` | `True` (100%) |
| `qwen3.5:4b` | `15,543.55 ms` | `25,518.10 ms` | `20,530.82 ms` (`15,474`–`26,167`) | `ollama_llm:qwen3.5:4b` | `True` (100%) |

*Optimization impact:* Compacting the letter prompt in `blind_arbiter.py` and adding `OLLAMA_NUM_GPU=0` (avoiding the local GTX 1650 CUDA warmup stall) reduced `qwen3.5:2b` latency from `>90s` timeout to `~14.2s` warm and `qwen3.5:4b` from `~51.8s` (with `CLM-SYN-003` timeouts) to `~20.5s` with 100% live generation and citation validity. These timings are machine-specific and require a reachable local Ollama; they are not part of the offline test path.

---

## 7. Automated Test Suite & Commands

- **Test Suite:** `.venv\Scripts\python.exe -m pytest -q` $\to$ **`101 passed`** covering schemas & JSON Schema Draft 2020-12 contract validation, Blind Arbiter AST isolation & citation gate, image agent SVG/blur/ONNX inference, multilingual FR/EN/AR document extraction & PyMuPDF fallback, end-to-end 4 official claims & perturbations, eval runner contract, upload hardening, SQLite persistence & cross-claim `dhash`, FastAPI endpoints, static UI assets, centralized config, and per-request offline toggle.

```powershell
# Launch UI + API (auto-seeds SQLite queue in offline mode on first boot)
.venv\Scripts\python.exe run.py

# Run offline CLI on a synthetic or custom claim
.venv\Scripts\python.exe -m backend.cli --offline --synthetic CLM-SYN-001 --output results/example-decision.json

# Run official 4-case + 38-case benchmark, RAG benchmark, and full test suite
.venv\Scripts\python.exe -m backend.eval_runner --offline --output results/eval-report.json
.venv\Scripts\python.exe -m backend.rag_benchmark --output results/rag-benchmark.json
.venv\Scripts\python.exe -m pytest -q
```

Each `eval-report.json` now carries `metadata` (UTC timestamp, git commit, Python/platform, offline flag, and label provenance) so reported numbers are reproducible.
