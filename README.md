# VeriClaim — Multimodal Auto Insurance Claim Triage & Blind Arbitration (`Squad leekan`)

VeriClaim is an end-to-end multimodal automobile insurance claim processing, fraud-scoring, and blind-arbitration prototype built for **HackShield Graduate Hackathon 2026 (Phase E2 — Data & AI Challenge)** on branch `BRANCH_leekan`.

It processes multimodal automobile claim dossiers (structured **Claim Forms**, real **VehiDE Vehicle Damage Photographs** or synthetic **SVG Diagrams**, **PDF / Text Repair Estimates**, **Policy Contracts**, and optional **Audio Statements**) into an explainable, schema-validated `EvidenceStore`, an auditable **Fraud-Risk Score**, a **100% citation-verified Coverage Decision**, and a **Draft Customer Decision / Settlement Letter**.

---

## Key Architectural Highlights

1. **100% Cloud Neural Inference — Zero Local ML Model Weights:**
   - **Vision Damage Specialist (`qwen/qwen3.8-27b` via Groq Cloud):** Analyzes real vehicle photographs (`.jpg`/`.png`, aligned with **VehiDE**'s 7 damage classes) without installing heavy local PyTorch/YOLO/Transformers weights, alongside deterministic XML parsing for synthetic `.svg` diagrams.
   - **Document & Hybrid Contract RAG Specialist (`pypdf` + `rank-bm25` + `openai/gpt-oss-20b`):** Extracts structured repair estimate attributes, screens for adversarial prompt-injection attacks, and performs section-aware BM25 lexical retrieval + cloud reranking over contract clauses (`C-01`..`C-05`).
   - **Blind Arbiter (`openai/gpt-oss-120b`):** Consumes **exclusively** the schema-validated `EvidenceStore` JSON (never raw images or raw files).
   - **Optional Audio Specialist (`whisper-large-v3-turbo`):** Transcribes claimant voice recordings via Groq Cloud.
2. **Non-Negotiable Safety & Traceability Invariants:**
   - **Deterministic Python Orchestrator (`src/vericlaim/orchestrator.py`):** Controls pipeline stages, retries, and explicit error states (`invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`).
   - **Strict `EvidenceStore` Schema Gate:** Validated against `contracts/evidence-store.schema.json` (JSON Schema Draft 2020-12).
   - **Citation & Payout Guard (`src/vericlaim/arbiter/citation_guard.py`):** Rejects any non-existent `evidence_id` or clause citation (`0%` hallucinated citations) and computes deductible subtraction deterministically (`Estimate - Deductible = Net Eligible Payout`).
   - **Calibrated Fraud vs. Ambiguity Separation:** Distinguishes missing evidence (`C-03` → `human_review`, low fraud score) from active cross-modal contradictions such as pre-dated invoices or severe amount inflation (`C-04` → `fraud_review`, without automatic fraud accusation).

---

## Architecture Diagram

```text
Incoming Claim Dossier (claim.json + JPG/PNG/SVG + PDF/TXT + Policy + Optional Audio)
    │
    ▼
[Stage 1: Deterministic Intake & Policy Validator] ──(invalid_input)──► Observable Error / Human Review
    │
    ├──► Vision Damage Agent (Groq qwen/qwen3.8-27b + SVG Parser) ──┐
    ├──► Document / PDF Agent (pypdf + gpt-oss-20b + PromptGuard) ──┼──► [Stage 3: Fraud & Consistency Engine]
    └──► Optional Audio Agent (Groq whisper-large-v3-turbo)       ──┘             │
                                                                                  ▼
                                                            [Stage 4: Hybrid BM25 + Cloud Contract RAG]
                                                                                  │
                                                                                  ▼
                                                      [Schema-Validated EvidenceStore (JSON Schema 2020-12)]
                                                                                  │  (0 raw bytes cross boundary)
                                                                                  ▼
                                                            [Stage 5: Blind Arbiter (Groq gpt-oss-120b)]
                                                                                  │
                                                                                  ▼
                                                       [Stage 6: Citation & Payout Guard + Draft Letter]
                                                 (covered | not_covered | human_review | fraud_review)
```

---

> **New to the project?** Open [`docs/VeriClaim_Guide.html`](docs/VeriClaim_Guide.html) in your browser (double-click it, no server needed) for a tabbed guide to usage, workflow and in-depth details. Then read [`docs/VeriClaim_Zero_to_Hero.html`](docs/VeriClaim_Zero_to_Hero.html) to learn how every part works inside, from the AI basics to the maths behind the scores.

## Quick Start & Installation

### 1. Create Virtual Environment & Install Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .          # or: pip install -e ".[dev]"  (adds pytest, httpx2, reportlab)
```

### 2. Configure Environment (`.env`)
Copy `.env.example` to `.env` and set your **Groq API Key** (works 100% free on the Groq Developer Free Tier; never commit `.env`):
```bash
cp .env.example .env
# Edit .env and set GROQ_API_KEY=gsk_...
```

*(Note: If `GROQ_API_KEY` is omitted, VeriClaim gracefully degrades to deterministic regex/EvidenceStore fallback for synthetic text/SVG claims while reporting `extraction_failed` on cloud-only raster photos.)*

### 3. Optional: Local `VehiDE` Dataset Setup
Follow [data/vehide/README.md](data/vehide/README.md) to extract the Apache 2.0 **VehiDE** dataset locally under `data/vehide/` (`0Train_via_annos.json`, `0Val_via_annos.json`, `image/image/`, `validation/validation/`). `.gitignore` ensures dataset images are never committed to GitHub. When present locally, VeriClaim automatically unlocks 6 additional held-out real-photo + generated-PDF benchmark claims (`CLM-VEH-001..006`) in both the CLI evaluator and Web Demo UI.

---

## Running VeriClaim

### A. Launch the Interactive Web Demo Dashboard (FastAPI + SPA)
```bash
uvicorn vericlaim.api.app:app --host 127.0.0.1 --port 8000
```
Open **`http://127.0.0.1:8000`** in your browser. The portal is a claims workspace with four pages in the sidebar, written in plain language so non-specialists can use it:
1. **Claims:** the claim list on the left (`CLM-DEMO-001`, `CLM-SYN-001..004`, and `CLM-VEH-001..006` when VehiDE is present, plus your uploads), each with its last status and fraud score; search, a status filter and **Check all**. On the right, the selected claim and its result: the outcome, the payable amount with its breakdown (repair estimate − deductible), what happens next, and whether it matches the expected answer. Details are in tabs: *Overview* (explanation with clickable evidence/clause IDs, warnings, policy clauses), *Evidence* (filterable `EvidenceStore` table), *Claim & files*, *Letter* (copy / download) and *Technical* (time per stage, per-call latency/tokens/cost, safety checks, raw JSON). **New claim** uploads your own photos, estimates and audio.
   - **Stress tests:** the menu next to **Run check** injects a missing estimate, a pre-dated invoice, a corrupted photo or a PDF prompt-injection attack.
   - **Copy link** reopens an exact result (`#/claims/<claim>/<run>`); **Print / PDF** prints a clean report. Keyboard: `R` run, `J`/`K` next/previous, `/` search.
2. **Review queue:** the human / fraud review queue with Open / Done / All filters. Approve, decline or request documents, with reviewer name and notes.
3. **Benchmark:** accuracy, routing, fraud F1, citation validity, latency, cost, per-claim results and stress-test outcomes.
4. **Help:** the four steps, keyboard shortcuts and a glossary of every term on screen.

The page is a single self-contained HTML file (no CDN), follows the system light/dark theme, and escapes all claim text before display.

### What's new in v0.2.0
- **Saved run history:** every check is stored in `.vericlaim_runs/` (atomic JSON files, max 200, oldest removed first), so recent checks and the review queue survive a restart. Set `VERICLAIM_RUNS_DIR` to move it, or `off` for memory only.
- **New endpoints:** `GET /api/runs?limit=20` (recent checks, newest first) and `GET /api/runs/{run_id}` (one full result). `/api/health` now reports the version and the saved run count.
- **Stage timings:** `telemetry.stage_timings_ms` breaks each run into intake, specialists, fraud, rag, schema_gate, arbiter, guards_and_letter, shown as a "Where the time went" bar in the portal.
- **Audio:** Whisper transcripts are cached by file hash and retried on temporary errors, like every other AI call.
- **Prompt Guard** is wired into document injection detection (threshold `PROMPT_GUARD_THRESHOLD`, default 0.90); the score is kept on the evidence.
- **Amount parsing:** repair estimates written as `1,850.00 EUR`, `1.850,00` or `1 850,00 €` are now read as 1850 (previously `1,850.00` became 1.85).
- **Portal redesign:** a claims workspace (claim list + detail with tabs), status filter and "Check all", payout breakdown, shareable result links, print / PDF, review queue with Open / Done filters, keyboard shortcuts, dark mode.
- **Docs:** [Team Guide](docs/VeriClaim_Guide.html) (how to use it) and [Zero to Hero](docs/VeriClaim_Zero_to_Hero.html) (how every part works, with real traces, maths, exercises and a demo script). Both open offline, or at `/guide` and `/learn` while the server runs.

### B. Run CLI on a Single Claim or Full Evaluation Suite
```bash
# Single claim dossier
python -m vericlaim.cli run-claim data/sample-claim/claim.json

# Full evaluation (Official Synthetic + Held-Out VehiDE+PDF + Perturbations)
python -m vericlaim.cli evaluate
```
Outputs are written to:
- `results/example-decision.json` (required decision artifact per `RESULTS_EXPECTATIONS.md`)
- `results/evaluation-summary.json` (complete metrics, confusion matrix, latency, and cost telemetry)

### C. Run Automated Tests (`pytest`)
```bash
pytest -v
```
Verifies JSON Schema compliance, `CitationGuard` hallucination rejection, Blind Arbiter execution with raw files physically deleted from disk, all 4 mandatory synthetic cases, perturbation resilience, real `VehiDE` photo triage, and FastAPI endpoints.

### D. Regenerate the 13-Section PDF Submission Report
```bash
python scripts/generate_pdf_report.py
```
Outputs `docs/VeriClaim_Squad_leekan_Report.pdf`.

---

## Summary of Starter Synthetic Suite Results

| Claim ID | Scenario | Decision | Route | Fraud Score | Net Payout | Cited Clauses |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| `CLM-DEMO-001` | French parking collision + 3 SVGs + 1,850 EUR estimate | `covered` | `automatic` | `0.08` | `1550.0 EUR` | `C-01`, `C-05` |
| `CLM-SYN-001` | Covered collision, complete evidence (300 EUR deductible) | `covered` | `automatic` | `0.08` | `1550.0 EUR` | `C-01`, `C-05` |
| `CLM-SYN-002` | Claimed 4,200 EUR front impact, missing repair estimate | `undetermined` | `human_review` | `0.18` | `0.0 EUR` | `C-03` |
| `CLM-SYN-003` | Pre-dated invoice (`2026-11-18` vs `2026-11-25`) & 5.3x inflation | `undetermined` | `fraud_review` | `0.96` | `0.0 EUR` | `C-01`, `C-04` |
| `CLM-SYN-004` | Mechanical engine failure without collision (`third_party_liability`) | `not_covered` | `automatic` | `0.08` | `0.0 EUR` | `C-02` |

---

## Repository Structure

```text
src/vericlaim/
  config.py                 Environment & Groq token pricing configuration
  orchestrator.py           Deterministic Python pipeline state machine
  cli.py                    CLI runner for single dossiers and benchmark evaluation
  models/                   Pydantic v2 contracts & JSON Schema Draft 2020-12 validator
  llm/groq_client.py        Zero-local-weight Groq Cloud client (text, vision, audio, cache)
  agents/                   Intake, Cloud Vision (qwen3.8-27b + SVG), PDF/Doc, and Audio agents
  rag/contract_rag.py       Section-aware BM25 + Cloud Reranker Contract RAG
  fraud/fraud_engine.py     Explainable cross-modal Fraud & Consistency scorer
  arbiter/                  Blind Arbiter (gpt-oss-120b), Citation Guard, and Letter Writer
  evaluation/runner.py      Synthetic + real VehiDE+PDF + perturbation evaluation suite
  api/                      FastAPI server, saved run history (run_store.py) and Web Portal (static/index.html)
tests/                      Pytest suites: pipeline end-to-end, LLM client resilience, web portal wiring, v0.2.0 upgrades
scripts/                    13-section Hackathon PDF report generator
results/                    Generated example-decision.json & evaluation-summary.json
docs/                       PDF report, Team Guide and Zero to Hero deep dive (HTML, open locally or at /guide and /learn)
```
