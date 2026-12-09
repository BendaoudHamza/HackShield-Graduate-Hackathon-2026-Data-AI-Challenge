# Architecture & Team Nexora-Ai Guide

## System Architecture

```mermaid
flowchart TD
    In["Claim Input (sample-claim / synthetic / 4-modality upload)"] --> Norm["Deterministic Ingestion & Domain Guard"]
    Norm -->|"non-auto / invalid schema"| ErrIn["ErrorState: invalid_input -> needs_human_review"]
    Norm -->|"valid auto dossier"| Orch["Deterministic Async Orchestrator (asyncio.TaskGroup)"]

    subgraph Specialists ["Parallel Specialists (Raw File Access)"]
        FormSp["Form & Policy Specialist"]
        ImgSp["Image Specialist (SVG + PNG + EXIF + Blur Check + Vision LLM)"]
        DocSp["Document Specialist (TXT/PDF/OCR + Prompt Injection Guard)"]
        AudSp["Audio Specialist (WAV Check + FreeLLMAPI ASR / Transcript + Injection Guard)"]
    end

    Orch --> FormSp
    Orch --> ImgSp
    Orch --> DocSp
    Orch --> AudSp

    FormSp -->|"ev-form-*, ev-policy-*"| ES["Validated EvidenceStore (Pydantic + JSON Schema)"]
    ImgSp -->|"ev-image-* / low_quality"| ES
    DocSp -->|"ev-pdf-* / extraction_failed"| ES
    AudSp -->|"ev-audio-* / low_quality"| ES

    GW["FreeLLMAPI Gateway (:3001/v1) + Deterministic Offline Fallback"] -.-> ImgSp
    GW -.-> DocSp
    GW -.-> AudSp

    ES --> Rag["Hybrid Contract RAG (BM25 + TF-IDF + Optional FreeLLMAPI Embeddings RRF)"]
    ES --> Aud["Deterministic Cross-Modal Consistency Auditor (Dates, Amounts, Zones, EXIF, Audio)"]
    Rag -->|"Clauses C-01..C-05"| Aud
    Aud --> Fraud["Pre-Payout Exclusion Gate + Hybrid Explainable Fraud Scorer"]
    Fraud -->|"enriched EvidenceStore"| Boundary

    subgraph Boundary ["STRICT BLIND ARBITRATOR BOUNDARY (Raw Files Unavailable)"]
        Arb["Blind Arbitrator (EvidenceStore + Clauses ONLY)"]
        Val["3-Level Citation & Math Validator"]
        Arb --> Val
        Val -->|"invalid citation (retry <= 2)"| Arb
        Val -->|"exhausted"| CitErr["ErrorState: citation_invalid -> needs_human_review"]
    end

    Val -->|"valid citations"| Route{"Deterministic Route Gate"}
    Route -->|"covered / not_covered"| Letter["Grounded Letter Writer"]
    Route -->|"human_review / fraud_review"| Review["SQLite Human Review Portal"]
```

## Module Ownership (2-Person Split)

- **Frozen Shared Contracts (`src/vericlaim/schemas/`, `src/vericlaim/config.py`, `pyproject.toml`)**
- **Person A — Multimodal Extraction, Consistency & Fraud**:
  - `src/vericlaim/ingestion/`
  - `src/vericlaim/specialists/` (`form_specialist.py`, `image_specialist.py`, `document_specialist.py`, `audio_specialist.py`)
  - `src/vericlaim/auditor/`
  - `src/vericlaim/fraud/`
- **Person B — Gateway, Orchestrator, RAG, Blind Arbitrator, API/CLI, UI & Eval**:
  - `src/vericlaim/llm/` (`client.py`, `freellmapi.py`)
  - `src/vericlaim/rag/`
  - `src/vericlaim/arbitrator/`
  - `src/vericlaim/orchestrator.py`
  - `src/vericlaim/storage/` & `src/vericlaim/telemetry/`
  - `src/vericlaim/eval/` (`runner.py`, `held_out_cases.py`, `rag_benchmark.py`, `vehide_eval.py`)
  - `src/vericlaim/api/`, `src/vericlaim/cli.py`, `frontend/` (Next.js + TypeScript + Tailwind CSS)

## Key Technical Decisions

1. **FreeLLMAPI + LiteLLM Dual-Mode**: Supports local OpenAI-compatible `FreeLLMAPI` gateways (`http://127.0.0.1:3001/v1`) with a 3-tier JSON parsing cascade and `X-Routed-Via` telemetry, while degrading gracefully to deterministic offline logic when unreachable.
2. **4-Modality Coverage**: Supports `form`, `image` (SVG XML/CairoSVG + JPEG/PNG EXIF & sharpness), `pdf`/`txt` (native PDF + Tesseract OCR + injection guard), and `audio` (WAV inspection + FreeLLMAPI ASR / transcripts).
3. **Pre-Payout Exclusion Gate**: Uncovered perils (`mechanical_failure` under Clause `C-02`) decline cleanly (`not_covered`, `low` fraud risk) instead of generating false-positive fraud alerts on shared sample fixtures.
4. **Structural Blindness**: `BlindArbitrator.arbitrate(evidence_store, clauses)` accepts no file paths or raw attachments, verified directly in `tests/test_arbitrator_blind.py`.
