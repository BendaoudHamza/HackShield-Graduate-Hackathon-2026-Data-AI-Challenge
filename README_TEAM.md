# VeriClaim — Team Runbook & Setup Guide (CORLEONE DUO)

> This document is the team-owned installation, runtime, and verification guide. The organizer-provided root `README.md`, `contracts/**`, and `data/**` remain untouched.

## 1. Prerequisites

- **Python**: `3.14+` (pinned in `.python-version` to `3.14`)
- **Package manager**: [`uv`](https://docs.astral.sh/uv/)
- **Node.js & npm**: Node `20+` (verified with Node `v24.12.0`) for the React 19 + Vite frontend
- **Optional — Local Scanned PDF OCR** (only required if you want OCR on image-only scanned PDFs; without these, scanned PDFs honestly return `scanned_ocr_required`):
  - **Tesseract OCR** (`5.4+`) with `eng` and `fra` language packs (`tesseract --list-langs` shows `eng`, `fra`)
  - **Poppler** (`pdftoppm` binary on `PATH`, e.g., via `winget install oschwartz10612.Poppler` on Windows)
  - Optional explicit overrides via environment variables: `VERICLAIM_TESSERACT_CMD` and `VERICLAIM_PDFTOPPM_CMD`

---

## 2. Backend Installation

### Core + Dev Dependencies (Offline Deterministic + Digital PDFs)
```powershell
uv sync
```

Core dependencies include `fastapi`, `uvicorn`, `pydantic`, `python-multipart`, `pypdf` (BSD-3-Clause), and `pillow` (MIT-CMU).

### Optional Pretrained Vision Extra (YOLO11m Car Damage Detection)
> **Licensing Notice**: `ultralytics` is licensed under **GNU AGPL-3.0**, and `shanexf/car-damage-yolo11m-ft` (`damage_best.pt`) is fine-tuned on CarDD under the CarDD dataset license agreement. This optional extra is for **prototype/hackathon evaluation only** and is **not commercially cleared**.

```powershell
uv sync --extra vision
```

Download the pinned checkpoint locally outside Git (`models/` is ignored by `.gitignore`):
```powershell
uv run python -c "from pathlib import Path; from huggingface_hub import hf_hub_download; d = Path('models/car-damage-yolo11m-ft'); d.mkdir(parents=True, exist_ok=True); print(hf_hub_download(repo_id='shanexf/car-damage-yolo11m-ft', filename='damage_best.pt', revision='0f389e0277d4c92bdeb97f69f6c5a17a76325a02', local_dir=str(d)))"
```

Optional explicit model path override:
```powershell
$env:VERICLAIM_DAMAGE_MODEL_PATH = "models/car-damage-yolo11m-ft/damage_best.pt"
```

---

## 3. Optional Server-Side Live LLM Configuration

By default, VeriClaim runs in **deterministic offline mode** (`llm_mode="deterministic"`), making zero external LLM calls.

To enable optional server-side live LLM execution (`GeneratorAgent` and `ReflectionAgent` only — policy, coverage, fraud, and routing remain strictly deterministic Python):
1. Copy `.env.example` to `.env` (never commit `.env`).
2. Configure server-side variables:
   - `LLM_API_KEY=...`
   - `LLM_MODEL=...`
   - `LLM_BASE_URL=...` (OpenAI-compatible endpoint)
3. The frontend never accepts, stores, or receives API keys; live mode is offered as an explicit opt-in only when `GET /api/system/status` reports `live_llm_available: true`.

---

## 4. Running the Application Locally

### Start the FastAPI Backend (`http://127.0.0.1:8000`)
```powershell
uv run uvicorn vericlaim.api:app --host 127.0.0.1 --port 8000 --reload
```

Exposed API routes:
- `GET /api/system/status` — runtime capabilities, upload limits, allowed extensions, live LLM availability
- `GET /api/dashboard/summary` — in-memory run metrics
- `GET /api/policies` — loaded policy catalogue and verbatim clause IDs
- `GET /api/fixtures/claims` — official synthetic/sample claims
- `GET /api/runs` & `GET /api/runs/{run_id}` — run history and polling
- `POST /api/runs/fixture/{claim_id}` — asynchronous fixture run (`HTTP 202`)
- `POST /api/runs/submit` — multipart manual claim + multi-file upload (`HTTP 202`)
- `GET /api/runs/{run_id}/attachments/{attachment_id}` — safe preview/download (`nosniff`, inline SVG blocked)

> **Persistence Note**: MVP run history and uploaded attachment sandboxes are stored in API process memory (`in_memory_ephemeral`) and are cleared when the FastAPI process restarts.

### Start the React 19 + Vite Frontend (`http://127.0.0.1:5173`)
```powershell
npm --prefix frontend install
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173` in your browser:
- `/` — Claims Overview & quick-run official fixtures
- `/claims` — Claims Management table & filters
- `/claims/new` — Manual New Claim submission & multi-file upload
- `/claims/:runId/details` — Claim Workspace (Evidence & Policy, AI Analysis, Decision Review + Provenance Drawer & safe attachment previews)
- `/settings` — Read-only backend capabilities & loaded policy catalogue

---

## 5. Verification & Test Commands

### Backend Offline Regression Suite (494 tests, no network/API keys required)
```powershell
uv run pytest -q
```

### Focused Multimodal & API Tests
```powershell
uv run pytest -v tests/test_image_analysis_agent.py tests/test_pretrained_image_backend.py tests/test_pdf_analysis_agent.py tests/test_pypdf_backend.py tests/test_multimodal_integration.py tests/test_api.py
```

### Opt-In Local Model & OCR Smoke Tests
```powershell
# Local YOLO11m checkpoint inference (requires --extra vision + models/car-damage-yolo11m-ft/damage_best.pt)
$env:VERICLAIM_RUN_LOCAL_VISION_SMOKE="1"; uv run pytest -v tests/test_local_vision_smoke.py

# Local Tesseract + Poppler OCR (requires tesseract eng+fra + pdftoppm)
$env:VERICLAIM_RUN_LOCAL_OCR_SMOKE="1"; uv run pytest -v tests/test_local_ocr_smoke.py
```

### Frontend Verification
```powershell
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
```

---

## 6. Key Project Deliverables

- Official synthetic evaluation report: [results/evaluation-report.md](results/evaluation-report.md)
- Minimum example decision JSON: [results/example-decision.json](results/example-decision.json)
- Per-claim real outputs: `results/claims/CLM-SYN-001.json` .. `CLM-SYN-004.json`
- Full technical report: [docs/report/technical-report.md](docs/report/technical-report.md)
- Dataset anomaly & normalization record: [docs/decisions/001-dataset-anomalies-and-schema-normalization.md](docs/decisions/001-dataset-anomalies-and-schema-normalization.md)
- Model, OCR & licensing record: [docs/decisions/multimodal-mvp-model-and-dependencies.md](docs/decisions/multimodal-mvp-model-and-dependencies.md)
