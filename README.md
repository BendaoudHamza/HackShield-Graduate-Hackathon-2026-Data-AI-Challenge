# VeriClaim — Multimodal Automobile Insurance Claims Processing (Team `blackrock`)

VeriClaim is a local, reproducible, multimodal automobile insurance claims verification and arbitration prototype built for the **HackShield Graduate Hackathon 2026**. It ingests heterogeneous claim bundles (claim forms, repair estimates in `.pdf` or `.txt`, and vehicle damage images in `.svg` or raster `.jpg`/`.png`), isolates raw files behind a strictly typed **`EvidenceStore`**, retrieves relevant policy clauses via hybrid RAG, computes an explainable fraud-risk score, and renders a traceable coverage decision or human-review escalation with **100% citation verification**.

> **Team `blackrock`**: Saaf Ayyoub (`saaf.ayyoub.eleve@ehtp.ac.ma`) & Yassine Safar (`safar.yassine.eleve@ehtp.ac.ma`) — Branch `BRANCH_blackrock`

---

## Key Capabilities & Non-Negotiable Guarantees

- **Deterministic Orchestrator (`src/vericlaim/orchestrator.py`)**: Pure Python `asyncio` workflow (never LLM-driven) with explicit error states (`invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`) and per-stage latency telemetry.
- **Strict `EvidenceStore` Boundary (`contracts/evidence-store.schema.json`)**: All outputs are validated with Pydantic v2 and `jsonschema` (Draft 2020-12). Downstream reasoning (Contract RAG, Fraud Aggregator, Consistency Auditor, Blind Arbiter) reads **only** the `EvidenceStore` — never raw attachments.
- **3-Level Citation Validator (`src/vericlaim/validation/citations.py`)**:
  - *Level 1*: Every cited `ev-*` and `C-*` ID must exist in the `EvidenceStore` or contract.
  - *Level 2*: Non-empty evidence and contract clause grounding is mandatory.
  - *Level 3*: Decision semantics (`covered`, `not_covered`, `human_review`, `fraud_review`) must match the cited clauses (`C-01`..`C-05`). Hallucinated citations are rejected explicitly (`citation_invalid`) and escalated to human review.
- **VehiDE Vision Integration (`src/vericlaim/vision/vehide.py`)**: Trained on real **VehiDE** training polygons (1,600 images / 4,050 regions) and evaluated on 600 VehiDE validation images (1,534 regions) using handcrafted color, Sobel HOG, Laplacian sharpness, and 3x3 spatial features with `HistGradientBoostingClassifier` + an automated image quality gate (`low_quality`).
- **Hybrid Contract RAG (`src/vericlaim/rag/contract_rag.py`)**: Section-aware clause parsing + `BM25Okapi` + TF-IDF cosine similarity + Reciprocal Rank Fusion (RRF) + legal-exclusion reranking.
- **Explainable Fraud Scorer (`src/vericlaim/fraud/fraud_aggregator.py`)**: Combines transparent cross-modal signals (pre-dated estimates, amount inflation, zone mismatch, early policy window, prompt injection) with a calibrated `LogisticRegression` scorer trained on disjoint synthetic FNOL vectors. Missing evidence triggers **human review (`C-03`)**, never an ungrounded fraud accusation.
- **100% Local & Reproducible**: Zero external paid API keys required (`$0.00/claim`), with an optional Ollama (`llama3.2:3b`) letter-drafting hook toggled via `.env`.

---

## Project Structure

```text
src/vericlaim/
  config.py                  # Environment & path settings (default local mode)
  schemas.py                 # Pydantic models + JSON Schema Draft 2020-12 validator
  orchestrator.py            # Deterministic async orchestrator & stage telemetry
  api.py                     # FastAPI REST backend & review queue endpoints
  static/index.html          # Interactive web portal (claims, EvidenceStore, review queue)
  cli.py                     # CLI (`demo`, `process`, `train-vision`, `evaluate`, `serve`)
  agents/
    intake.py                # Schema intake validator & TF-IDF domain classifier
    form_agent.py            # Claim form & policy validity specialist
    document_agent.py        # TXT/PDF extractor + corruption & prompt-injection guard
    image_agent.py           # SVG semantic/overlay parser + VehiDE raster classifier
    consistency_auditor.py   # Cross-modal temporal, financial & completeness auditor
    arbiter.py               # Blind arbiter (accepts EvidenceStore only)
    letter_drafter.py        # Settlement / decline / review letter generator
  rag/contract_rag.py        # Hybrid BM25 + TF-IDF RRF + legal reranker
  fraud/fraud_aggregator.py  # Explainable ML + rule-based fraud scorer
  validation/citations.py    # 3-level citation validator
  vision/vehide.py           # VehiDE loader, quality gate, feature extractor & trainer
  eval/
    benchmark.py             # 50-claim held-out benchmark (ReportLab PDFs + VehiDE imgs)
    perturbations.py         # 8 fault-injection, security & citation-rejection tests
tests/                       # Automated pytest suite (10 test suites)
results/                     # Saved JSON outputs & evaluation metrics
report/                      # LaTeX source, vector PDF figures, and compiled PDF report
```

---

## Installation & Quickstart

### 1. Create Virtual Environment & Install Dependencies
```powershell
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
uv pip install --python .venv\Scripts\python.exe -e . --no-deps
```

### 2. Optional: Place VehiDE Dataset Locally
Follow [data/vehide/README.md](data/vehide/README.md) to extract VehiDE into `data/vehide/` (ignored by Git). A pre-trained compact model is already included at `models/vehide_damage_model.joblib` (1.50 MB), or you can re-train locally:
```powershell
.venv\Scripts\python.exe -m vericlaim train-vision --train-limit 1600 --val-limit 600
```

### 3. Run the Starter Sample & Official Synthetic Suite
```powershell
.venv\Scripts\python.exe -m vericlaim demo
```
Outputs are saved to `results/example-decision.json` and `results/synthetic-results.json`.

### 4. Run Full 50-Claim Held-Out Benchmark, Perturbations & Automated Tests
```powershell
.venv\Scripts\python.exe -m vericlaim evaluate --n-claims 50
.venv\Scripts\pytest.exe -v
```

### 5. Launch the Interactive FastAPI Web Portal
```powershell
.venv\Scripts\python.exe -m vericlaim serve --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` in your browser to run synthetic claims, inspect the `EvidenceStore` and citations, and resolve human-review queue items.

---

## Summary of Measured Results

- **Official Starter Cases (`CLM-SYN-001..004` + `CLM-DEMO-001`)**: **5/5** exact match on decisions, routing, fraud risk levels, eligible deductible amounts (`1550.0 EUR` on `CLM-SYN-001`), and required contract citations (`C-01`..`C-05`).
- **Held-Out 50-Claim Benchmark** (generated with real ReportLab PDFs & VehiDE validation images):
  - Decision Accuracy: **100.0%** | Routing Accuracy: **100.0%** | Citation Validity: **100.0%**
  - Human & Fraud Review Rate: **40.0%** (20/50 claims escalated appropriately)
  - Fraud Detection (`score >= 0.60`): Precision = **1.00**, Recall = **0.75**, F1 = **0.8571**, ROC-AUC = **0.9781**
  - Mean Latency: **81.71 ms/claim** (p95: **112.94 ms/claim**), Cost: **\$0.00/claim**
- **Perturbation & Fault-Injection Suite**: **8/8** passed (missing document, corrupted PDF, blank image, pre-dated estimate, 4x amount inflation, PDF prompt injection, out-of-domain home claim, hallucinated citation rejection).
- **VehiDE Validation (1,534 damage regions / 600 images)**: 7-class Top-1 Accuracy = **53.85%**, Top-2 Accuracy = **74.90%**, Macro-F1 = **0.4804**; 3-class Severity Accuracy = **76.63%**.
- **Full Technical Report**: See [report/blackrock_vericlaim_report.pdf](report/blackrock_vericlaim_report.pdf).
