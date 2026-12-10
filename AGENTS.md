# VeriClaim — Project Instructions for Antigravity

## Project context

This repository is the CORLEONE DUO implementation of VeriClaim for the AXA HackShield Graduate Hackathon 2026 Data & AI Challenge.

The goal is to build a prototype that processes synthetic automobile-insurance claim files, extracts structured evidence from multiple modalities, retrieves applicable policy clauses, computes explainable fraud-risk indicators, and produces a traceable coverage decision or a human-review route.

Team: Yassir Bahraoui and Salim.
GitHub fork: `Yes-sir404/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`.
Working branch: `BRANCH_CORLEONE-DUO`.

## Authoritative project documents

Before changing architecture or implementation, inspect the current contents of:

- `README.md`
- `BRIEF.md`
- `ARCHITECTURE.md`
- `DATASETS.md`
- `EVALUATION.md`
- `EVALUATOR_GUIDE.md`
- `RESULTS_EXPECTATIONS.md`
- `SUBMISSION.md`
- `contracts/evidence-store.schema.json`
- `data/sample-claim/`
- `data/synthetic-dataset/README.md`
- `data/synthetic-dataset/claims.json`
- `data/synthetic-dataset/policies.json`
- `data/synthetic-dataset/contracts/auto-policy-synthetic.md`
- `data/synthetic-dataset/expected-results.json`

The starter-kit contracts and evaluation documents take precedence over assumptions or generic AI-agent patterns. If two repository documents appear inconsistent, report the conflict explicitly and do not silently invent a resolution.

## Current environment (verify before relying on it)

The developer machine is Windows and uses PowerShell.

Known setup from the handoff:

- Python `3.14.2`
- `uv` manages the project and virtual environment
- Pydantic `2.x` is a runtime dependency
- Pytest is a development dependency
- `.python-version` pins Python `3.14`
- `.venv/` is ignored by Git
- The project is intended to run with `uv run ...`
- The last reported test run showed four EvidenceStore tests passing. Re-run the tests and inspect the actual files; do not assume the current working tree still matches this report.

Use `uv` commands only for project dependency and execution management:

- Add dependencies with `uv add ...` or `uv add --dev ...`.
- Synchronize with `uv sync`.
- Run tests with `uv run pytest -q` or `uv run pytest -v`.
- Run Python with `uv run python ...`.
- Do not introduce `requirements.txt` or use bare `pip install` for project dependencies unless the team explicitly requests a migration.

## Architecture invariants

1. Keep orchestration deterministic Python code. Do not let an LLM decide which mandatory validation or compliance steps to skip.
2. Specialist components may inspect only the source files relevant to their task and must write structured outputs to the EvidenceStore.
3. The final decision arbiter must receive only validated EvidenceStore data and the relevant retrieved contract clauses. It must never receive raw claim files, raw images, or raw documents.
4. Every evidence citation in a decision must refer to an `evidence_id` that exists in the validated EvidenceStore.
5. Validate contract-clause citations against clauses that actually exist in the provided synthetic contract.
6. Coverage outcome and fraud risk are separate dimensions. A claim may be not covered while having low fraud risk. A fraud signal is not proof of fraud.
7. Missing required evidence should normally produce a human-review/undetermined outcome, not an automatic fraud accusation.
8. Material contradictions should be recorded with their sources and routed for fraud review; do not automatically declare the claimant guilty.
9. Invalid model output or invalid citations must be rejected explicitly and remain observable in logs/tests.
10. Never claim that a prediction or risk score is certain unless the evidence supports that claim.

## EvidenceStore guidance

Use `contracts/evidence-store.schema.json` as the source contract. Keep Pydantic models aligned with its required properties, enum values, patterns, and numeric bounds.

The current intended model concepts are:

- `Evidence`: one structured fact extracted from a form, image, PDF/document, audio, or contract.
- `FraudAssessment`: a bounded score plus explainable signals.
- `ConsistencyReport`: `consistent`, `ambiguous`, or `inconsistent`, with explanatory issues.
- `EvidenceStore`: claim metadata plus evidence records, fraud assessment, and consistency report.

Evidence IDs must follow the contract pattern `^ev-[a-z0-9-]+$`. Within one EvidenceStore, IDs must be unique because citations must resolve unambiguously. If duplicates are found, reject the invalid EvidenceStore (or explicitly resolve/deduplicate the extraction upstream); do not silently keep an arbitrary duplicate. This is an evidence-integrity rule, not a reason to automatically reject the customer's original claim.

Preserve evidence provenance (`source_type` and `source_ref`) whenever possible. Do not fabricate a source reference or confidence value. Keep `attributes` structured and relevant to the source.

## Dataset and privacy rules

- Use only the synthetic data supplied by the challenge unless the team explicitly approves a properly licensed public dataset.
- Never add real customer data, personal data, vehicle registrations, addresses, signatures, API keys, passwords, or access tokens to the repository.
- Do not commit the full VehiDE dataset or other large external datasets. Keep local dataset files ignored and document their source, licence, and usage.
- `data/sample-claim/` is the minimal demonstration input and should remain usable without downloading VehiDE.
- The synthetic four-case pack is for development and evaluator compatibility. Do not tune prompts or thresholds only against those four cases and then claim general performance.
- The supplied `repair-estimate.txt` is a readable synthetic document used as a document modality. It may be parsed as text; do not pretend it is a real PDF file.

## Implementation workflow

- Work in small, testable vertical slices. Do not build all agents, RAG, vision models, a UI, and APIs in one step.
- First inspect the actual repository and current Git state. Preserve all existing user changes. Never run destructive commands such as `git reset --hard`, `git clean -fd`, or overwrite existing files without explicit approval.
- Before editing, state the intended files and the narrow objective.
- After every implementation slice, add or update tests and run `uv run pytest`.
- Keep modules focused, use type hints, and handle malformed/missing inputs explicitly.
- Avoid unnecessary heavy dependencies, model downloads, cloud services, or API keys until a working deterministic baseline exists.
- Do not change the organizer-provided contract, datasets, or expected labels to make tests pass. If a change seems necessary, explain why first.
- Do not create duplicate project roots or nest another project directory inside this repository.
- Do not commit `.venv/`, raw external datasets, secrets, or generated temporary files.

## Suggested next implementation slice

After auditing the current code and confirming the existing tests, propose (do not immediately implement) a small deterministic ingestion slice:

1. Load and validate `data/sample-claim/claim.json`.
2. Parse the supplied `repair-estimate.txt` as a text document.
3. Extract the incident date, incident description, declared amount, policy ID, estimate reference, damaged zones, estimate amount, and estimate date where available.
4. Convert extracted facts into Pydantic `Evidence` records with stable, unique IDs and truthful provenance.
5. Assemble and validate an `EvidenceStore`.
6. Add tests for valid input, missing file, malformed JSON, missing field, malformed amount/date, and evidence provenance.

Do not add computer vision, RAG, fraud ML, an LLM, or a web UI in this slice. Those should be added only after the deterministic ingestion pipeline is working and tested.

## Definition of done for each task

At the end of each task, report:

- What changed and why.
- Files created or modified.
- Commands executed.
- Test results (include passed/failed counts).
- Known limitations and assumptions.
- The next smallest recommended task.

Do not claim a task is complete unless the relevant tests were actually run and their results are reported.
## Organizer-Provided Files — STRICT READ-ONLY POLICY

The following files were provided by the hackathon organizers.
They are the official source of truth and MUST NEVER be modified.

### Official root documentation
- README.md
- BRIEF.md
- ARCHITECTURE.md
- DATASETS.md
- EVALUATION.md
- EVALUATOR_GUIDE.md
- RESULTS_EXPECTATIONS.md
- SUBMISSION.md
- COLLABORATION.md

### Official contracts
- contracts/**

### Official datasets and fixtures
- data/**

### Additional organizer files
- .env.example
- Sinistres_Fraude_VeriClaim_Fiche_Projet_Hackathon 1 1.docx

### Forbidden operations

Never:
- Edit or overwrite these files.
- Delete or rename them.
- Reformat or automatically format them.
- Move them into another directory.
- Change their examples or expected results.
- Modify original dataset records to make tests pass.

You may READ and ANALYZE them.

If an inconsistency is discovered, document it in a separate team-owned
file under docs/decisions/ without changing the original source.

### Team-owned files

The following are editable by the development team:
- AGENTS.md
- .gitignore (preserve all existing organizer entries)
- pyproject.toml
- uv.lock
- .python-version
- src/**
- tests/**
- docs/**
- results/**

The original root README.md must remain unchanged.
Put team implementation documentation in docs/ or README_TEAM.md.