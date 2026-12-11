# VeriClaim — Team Runbook & Submission Guide

> This document is the team-owned installation, execution, and verification guide for **VeriClaim** (AXA HackShield Graduate Hackathon 2026 — Data & AI Challenge). All organizer-provided root files (`README.md`, `contracts/**`, `data/**`, `.env.example`) remain untouched.

## Official Team Information

| Field | Details |
|---|---|
| **Team Name** | **CORLEONE DUO** |
| **Member 1** | Yassir Bahraoui — `yassir.bahraoui.87@edu.uiz.ac.ma` |
| **Member 2** | Laghrib Salim — `sa.laghrib@edu.umi.ac.ma` |
| **Fork Repository** | `Yes-sir404/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge` |
| **Official Submission Branch** | `BRANCH_CORLEONE-DUO` |

---

## 1. Prerequisites

- **Python**: `3.14+` (pinned in `.python-version` to `3.14`)
- **Python package manager**: [`uv`](https://docs.astral.sh/uv/)
- **Node.js & npm**: Node `20+` (verified with Node `v24.12.0`) for the React 19 + Vite frontend
- **Optional — Local Scanned PDF OCR** (only required to run OCR on image-only scanned PDFs; without these binaries, scanned PDFs honestly return `status="scanned_ocr_required"` with `ocr_applied=false`):
  - **Tesseract OCR** (`5.4+`) with `eng` and `fra` language packs (`tesseract --list-langs` lists `eng` and `fra`)
  - **Poppler** (`pdftoppm` binary available on `PATH`, e.g. via `winget install oschwartz10612.Poppler` on Windows)
  - Optional explicit binary overrides: `VERICLAIM_TESSERACT_CMD` and `VERICLAIM_PDFTOPPM_CMD`

---

## 2. Installing Dependencies & Obtaining Model Weights

### Core + Dev Dependencies (Offline Deterministic Pipeline + Digital PDFs)
```powershell
uv sync
```

Core runtime dependencies include `fastapi`, `uvicorn`, `pydantic`, `python-multipart`, `pypdf` (BSD-3-Clause), and `pillow` (MIT-CMU).

### Optional Pretrained Vision Extra (YOLO11m Car Damage Detection)
> **Licensing Notice**: `ultralytics` is licensed under **GNU AGPL-3.0**, and `shanexf/car-damage-yolo11m-ft` (`damage_best.pt`) is fine-tuned on CarDD under the CarDD dataset license agreement. This optional extra is for **prototype/hackathon evaluation only** and is **not commercially cleared**.

```powershell
uv sync --extra vision
```

Download the pinned checkpoint locally outside Git (`models/` is ignored by `.gitignore`):
```powershell
uv run python -c "from pathlib import Path; from huggingface_hub import hf_hub_download; d = Path('models/car-damage-yolo11m-ft'); d.mkdir(parents=True, exist_ok=True); print(hf_hub_download(repo_id='shanexf/car-damage-yolo11m-ft', filename='damage_best.pt', revision='0f389e0277d4c92bdeb97f69f6c5a17a76325a02', local_dir=str(d)))"
```

Expected local path (optional override via environment variable):
```powershell
$env:VERICLAIM_DAMAGE_MODEL_PATH = "models/car-damage-yolo11m-ft/damage_best.pt"
```

### Frontend Dependencies
```powershell
npm --prefix frontend install
```

---

## 3. Environment Configuration

By default, VeriClaim executes in **deterministic offline mode** (`llm_mode="deterministic"`, `early_exit_mode="shadow"`, `shadow_evidence_agent=false`), making zero external LLM calls and incurring `$0` external API cost.

To enable optional server-side live LLM execution (`GeneratorAgent` and `ReflectionAgent` only — policy lookup, `CoverageEngine`, `FraudAssessment`, and `DecisionRouter` remain strictly deterministic Python):

1. Copy `.env.example` to `.env` (never commit `.env` or API credentials).
2. Set server-side OpenAI-compatible variables in `.env`:
   - `LLM_API_KEY=<your-provider-key>`
   - `LLM_MODEL=<model-identifier>`
   - `LLM_BASE_URL=<provider-base-url>`
3. API keys remain strictly server-side; the frontend exposes live LLM mode as an explicit opt-in only when `GET /api/system/status` reports `live_llm_available: true`.

---

## 4. Running the Backend & Frontend

### Start the FastAPI Backend (`http://127.0.0.1:8000`)
```powershell
uv run uvicorn vericlaim.api:app --host 127.0.0.1 --port 8000 --reload
```

Exposed REST routes:
- `GET /api/system/status` — runtime capabilities, upload limits, allowed extensions, live LLM availability
- `GET /api/dashboard/summary` — aggregated metrics across currently stored runs
- `GET /api/policies` — loaded policy catalogue and verbatim clause IDs
- `GET /api/fixtures/claims` — official synthetic/sample claims
- `GET /api/runs` & `GET /api/runs/{run_id}` — run history and asynchronous status polling
- `POST /api/runs/fixture/{claim_id}` — asynchronous official fixture execution (`HTTP 202`)
- `POST /api/runs/submit` — multipart manual claim submission + multi-file upload (`HTTP 202`)
- `GET /api/runs/{run_id}/attachments/{attachment_id}` — safe preview/download (`X-Content-Type-Options: nosniff`, inline SVG execution blocked)

> **Persistence Limitation**: Run history and uploaded attachment sandboxes are stored in FastAPI process memory (`in_memory_ephemeral`) and are **cleared when the API server restarts**.

### Start the React 19 + Vite Frontend (`http://127.0.0.1:5173`)
```powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

Key routes:
- `/` — Claims Overview & quick-run official synthetic claims
- `/claims` — Claims Management table and filters
- `/claims/new` — Manual New Claim form (catalogue policies only) + multi-file upload
- `/claims/:runId/details` — Claim Workspace (`Evidence & Policy`, `AI Analysis`, `Decision Review`, safe attachment previews, and Provenance Inspector)
- `/settings` — Backend capabilities and policy catalogue inspector

---

## 5. Executing the Claims Pipeline & Reproducible Evaluation CLI

### Run a Single Official Synthetic Claim via Python
```powershell
uv run python -c "import json; from pathlib import Path; from vericlaim.orchestration.pipeline import ClaimsPipeline; res = ClaimsPipeline(early_exit_mode='shadow').run_from_synthetic_claim('CLM-SYN-001', Path('data/synthetic-dataset/claims.json'), Path('data/synthetic-dataset/policies.json')); print(json.dumps(res.to_evaluator_dict(), indent=2))"
```

### Run the Reproducible Offline Evaluation Suite
```powershell
uv run python -m scripts.evaluation.run_evaluation --pipeline-repeats 10 --pdf-repeats 5 --ocr-repeats 3
```

This runs all 4 official synthetic claims, 4 degraded/false-positive perturbations, the digital `pypdf` and local `Tesseract` OCR controlled synthetic suites, and vision ground-truth/error audits without modifying any organizer dataset, expected output, or model threshold.

---

## 6. Verification & Test Commands

### Backend Offline Regression Suite (`499 passed, 6 skipped` — no network/API keys required)
```powershell
uv run pytest -q
```

### Focused Multimodal, API & Evaluation Tests
```powershell
uv run pytest -v tests/test_image_analysis_agent.py tests/test_pretrained_image_backend.py tests/test_pdf_analysis_agent.py tests/test_pypdf_backend.py tests/test_multimodal_integration.py tests/test_api.py tests/test_evaluation_scripts.py
```

### Opt-In Local Model & OCR Smoke Tests
```powershell
# Local YOLO11m checkpoint inference (requires --extra vision + models/car-damage-yolo11m-ft/damage_best.pt)
$env:VERICLAIM_RUN_LOCAL_VISION_SMOKE="1"; uv run pytest -v tests/test_local_vision_smoke.py

# Local Tesseract + Poppler OCR (requires tesseract eng+fra + pdftoppm)
$env:VERICLAIM_RUN_LOCAL_OCR_SMOKE="1"; uv run pytest -v tests/test_local_ocr_smoke.py
```

### Frontend Static Verification
```powershell
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
```

---

## 7. Understanding the Generated Deliverables

| Deliverable | Path | Purpose |
|---|---|---|
| **Final PDF Report** | [docs/report/VeriClaim_Final_Report.pdf](docs/report/VeriClaim_Final_Report.pdf) | Complete formatted hackathon report matching `docs/report/technical-report.md` |
| **Markdown Technical Report** | [docs/report/technical-report.md](docs/report/technical-report.md) | Authoritative Markdown source of the final report |
| **Demo Walkthrough Script** | [docs/presentation/demo-script.md](docs/presentation/demo-script.md) | 5–8 minute live demonstration & defense Q&A guide aligned with `SUBMISSION.md` |
| **Example Decision Output** | [results/example-decision.json](results/example-decision.json) | Real `CLM-SYN-001` evaluator output (`coverage_determinacy="determinate"`, `coherence_passed=true`, no fabricated `confidence`, `fraud_score=null` in deterministic mode) |
| **4 Official Synthetic Outputs** | `results/claims/CLM-SYN-001.json` .. `CLM-SYN-004.json` | Complete deterministic audit bundles (evidence store, specialist outputs, coverage, fraud, routing) |
| **Evaluation Report** | [results/evaluation-report.md](results/evaluation-report.md) | 4-claim comparison, exact numerator/denominator citation integrity, `CLM-SYN-004` contractual mismatch, perturbations |
| **Model & Operational Evaluation** | [results/model-evaluation.md](results/model-evaluation.md) | Tier-separated evaluation (GT `Not evaluated` vs. controlled synthetic vs. smoke observations vs. latency/memory) |
| **Machine-Readable Metrics** | [results/evaluation-metrics.json](results/evaluation-metrics.json) | Reproducible JSON output generated by `scripts/evaluation/run_evaluation.py` |
| **Architecture & Dataset Decisions** | [docs/decisions/001-dataset-anomalies-and-schema-normalization.md](docs/decisions/001-dataset-anomalies-and-schema-normalization.md), [docs/decisions/multimodal-mvp-model-and-dependencies.md](docs/decisions/multimodal-mvp-model-and-dependencies.md) | Organizer fixture anomaly analysis & model/OCR licensing records |
