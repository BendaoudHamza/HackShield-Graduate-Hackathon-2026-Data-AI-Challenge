# VeriClaim — team bigote's

HackShield Graduate Hackathon 2026 (AXA), Data & AI challenge, **advanced level**.
Team: Alae Azzaoui, Labib Layachi.

VeriClaim turns an auto insurance claim (form, documents, photos) into a **traceable decision**:

- coverage decision (`covered` / `not_covered` / `undetermined`);
- route (`automatic` / `human_review` / `fraud_review`);
- explainable fraud score;
- draft letter.

Every statement cites an `evidence_id` that exists in the EvidenceStore.

> Original starter-kit README: [docs/starter-kit/README.md](docs/starter-kit/README.md). Brief: [BRIEF.md](BRIEF.md).

## Highlights

- **Multi-agent pipeline** in deterministic Python: parallel specialists (form, document, image, contract) with timeouts and retries.
- **Blind arbiter** that reads only the EvidenceStore, and a **citation validator** (max 2 regenerations, then human review).
- **Deterministic guardrails**: missing evidence -> `human_review`, high fraud risk -> `fraud_review`.
- **Clause-level RAG**: BM25 (the evaluated default), with optional bge embeddings + reranker (`RAG_USE_DENSE=true`, not evaluated).
- **YOLOv8-seg** damage detection trained on VehiDE (GPU on Kaggle, CPU inference), checked on 11 real photos.
- **LLM via LiteLLM -> OpenRouter**, with structured output, cost tracking and a **deterministic fallback** (runs fully offline).
- **Per-claim tracing** (latency, tokens, cost), SQLite storage, FastAPI backend, React frontend.
- **Evaluation** on the 4 reference cases, a dev split (22 cases) and a **blind hidden split** (40 cases), plus fault injection (agent or LLM down).

## Repository layout

```text
backend/            Python package `vericlaim` + tests             -> backend/README.md
  vericlaim/        schemas, agents, orchestrator, rag, llm, storage, tracing, api
frontend/           React + Vite + TypeScript + Tailwind           -> frontend/README.md
eval/               generated dev and hidden splits                 -> eval/README.md
notebooks/          YOLOv8-seg training on VehiDE (Kaggle)          -> notebooks/README.md
models/             local model weights (git-ignored)               -> models/README.md
data/               synthetic claims, contract, real photos         -> data/README.md
results/            evaluation reports, YOLO metrics                -> results/README.md
contracts/          EvidenceStore JSON Schema (starter kit)
docs/               project documentation (see below)
```

## Install (Windows, conda)

```powershell
conda create -n vericlaim python=3.11 -y
conda activate vericlaim
cd backend
pip install -e ".[dev]"          # core + tests
# pip install -e ".[dev,ml]"     # + YOLOv8, OpenCV, embeddings, reranker (large download)
cd ..
Copy-Item .env.example .env      # then set LLM_API_KEY (optional)
```

- Without an API key (or with `LLM_ENABLED=false`) VeriClaim runs in deterministic fallback mode.
- Image agent: install the `ml` extra and copy the trained weights to `models/vehide-yolov8-seg.pt` (shared out of band, see [models/README.md](models/README.md)). Without them, photos give an explicit `extraction_failed` and the rest of the pipeline works.

## Run

```powershell
cd backend
pytest                                        # tests
python -m vericlaim.orchestrator              # the 4 reference cases + the sample claim
python -m vericlaim.evaluation all            # evaluation reports (results/README.md)
uvicorn vericlaim.api.main:app --reload       # API on http://127.0.0.1:8000
```

Check `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/docs`, then run a case with `POST /cases/CLM-SYN-001/run`. Example output: [results/example-decision.json](results/example-decision.json).

Web interface (second terminal, Node.js 20.19+ or 22+):

```powershell
cd frontend
npm install
npm run dev                                   # http://localhost:5173
```

Details: [frontend/README.md](frontend/README.md).

## Results

Reference cases (organizers' test sequence), all four as expected:

| Case | Decision | Route | Citations |
|---|---|---|---|
| CLM-SYN-001 | covered (eligible 1550 EUR) | automatic | C-01, C-05 |
| CLM-SYN-002 | undetermined | human_review | C-03 |
| CLM-SYN-003 | undetermined (fraud score 0.73) | fraud_review | C-01, C-04 |
| CLM-SYN-004 | not_covered | automatic | C-02 |

Blind hidden split (40 generated cases, run once): decision 100 %, route 100 %, **exact match 92.5 %**, fraud F1 1.00, valid citations 100 %, **0 unsafe automatic payments**, also under simulated outages. Damage model: mask mAP50 0.42 on VehiDE validation; 8 / 11 real photos correct, 0 missed, 3 refused as low quality. Adversarial tests (prompt injection, out-of-domain claims, fairness probes): 72 / 72 checks, 0 unsafe payments, after fixing the one flaw they found. Details: [results/README.md](results/README.md).

## Documentation

Index: [docs/README.md](docs/README.md).

- [docs/configuration.md](docs/configuration.md): environment variables and LLM modes
- [docs/development.md](docs/development.md): setup, daily commands, conventions, troubleshooting
- [docs/architecture.md](docs/architecture.md): components and data flow
- [docs/design-decisions.md](docs/design-decisions.md): choices and rejected alternatives
- [docs/error-states.md](docs/error-states.md): error states and routing rules
- [docs/evaluation-protocol.md](docs/evaluation-protocol.md): datasets and metrics
- [docs/limitations.md](docs/limitations.md): known limits
- [docs/api.md](docs/api.md): HTTP API reference
- **[docs/report/vericlaim-report.pdf](docs/report/vericlaim-report.pdf)**: the PDF report asked by the organizers
- [docs/presentation/](docs/presentation/VeriClaim%20HackShield%202026%20defense.pdf): the defense slides (PDF)
- [docs/submission.md](docs/submission.md): where each submission item lives
- [docs/demo-script.md](docs/demo-script.md): 7-minute demo and answers to the defense questions

## Security and data

- Secrets stay in the local `.env` (git-ignored). Only `.env.example` is versioned.
- All claim data is synthetic. VehiDE (Apache 2.0) is downloaded locally and never committed.
- The 11 real car photos come from Pexels (free licence); licence plates and window stickers are blurred.
