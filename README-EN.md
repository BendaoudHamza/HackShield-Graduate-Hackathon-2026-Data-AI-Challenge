# VeriClaim Hackathon

VeriClaim is a prototype for triaging and adjudicating insurance claims. It receives an automobile claim file and produces a traceable decision, a fraud-risk score, and a draft letter.

This repository is the starter kit for teams. It contains the challenge brief, recommended scope, exchange contracts, a demo claim, and the evaluation rubric.

## Quick start

1. Read [BRIEF.md](BRIEF.md), then choose your ambition level.
2. Review the [EvidenceStore contract](contracts/evidence-store.schema.json).
3. Run the initial input reader on [data/sample-claim](data/sample-claim/).
4. Measure your results using [EVALUATION.md](EVALUATION.md).
5. Evaluators should follow [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Complete [SUBMISSION.md](SUBMISSION.md) before the presentation.
7. Follow [COLLABORATION.md](COLLABORATION.md) for branch workflow and access details.
8. Use [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md) for required results and metrics.

## Reading the demo claim inputs

The initial reader loads `data/sample-claim/claim.json` and every file listed in its `attachments` field. From the repository root, run:

```bash
python3 scripts/read_claim_inputs.py
```

The reader checks that the manifest is valid and that the referenced attachments exist and can be read. It does not analyze images or extract document contents yet. `expected-evidence-store.json` is reference output for later comparison, not an input to the claim-processing pipeline.

## Team task

Build a prototype that transforms an automobile claim file into a usable and verifiable decision.

At a minimum, the prototype should:

- receive and validate a claim file;
- analyze at least two modalities, such as a form plus an image or a form plus a document;
- produce structured findings in the EvidenceStore;
- retrieve relevant policy clauses and cite the evidence used;
- calculate a fraud-risk score with explainable signals;
- make a decision or route the claim for human review;
- handle at least one missing file, contradictory information, or invalid output;
- provide a demonstration, tests, and measurements;
- document technical choices, limitations, latency, and estimated cost.

Teams may choose the basic, intermediate, or advanced level described in [BRIEF.md](BRIEF.md). Prioritize a complete, measured workflow over superficial coverage of every modality.

## Recommended primary dataset

The project recommends **VehiDE** for automobile damage analysis. It contains approximately 13,945 high-resolution photos and more than 32,000 annotated instances. The dataset page lists an Apache 2.0 license. Reproducible download instructions are in [data/vehide/README.md](data/vehide/README.md).

The images are not included in GitHub because of their size; each team downloads them locally.

The synthetic case pack also includes claim forms, policies, contract clauses, and expected results for testing the complete workflow: [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).

## Non-negotiable principles

- Demo data is synthetic: never commit real personal data.
- The adjudicator reads only the EvidenceStore, never the raw attachments.
- Every decision assertion must cite an existing `evidence_id`.
- Invalid output must be explicitly rejected and remain observable.
- Secrets must stay in a local `.env` file and must never be committed.

## Structure

```text
BRIEF.md                 Challenge and objectives
ARCHITECTURE.md          Target architecture and demo workflow
DATASETS.md              Approved data and privacy rules
EVALUATION.md            Metrics and scoring rubric
SUBMISSION.md            Team submission checklist
EVALUATOR_GUIDE.md       Shared evaluation procedure
contracts/               JSON contracts for agent interfaces
data/sample-claim/       Synthetic demo claim
data/synthetic-dataset/  Synthetic cases, policies, and contract
data/vehide/             Instructions for the primary image dataset
scripts/                 Starter scripts
tests/                   Automated tests
```

## Optional services

A local implementation is acceptable. The following services are optional: an LLM provider, Supabase for persistence, and Langfuse for observability. Teams should document their choices and their prototype's limitations.

## Data licensing

Each team must check the licenses of external datasets it uses and cite them in its presentation. The `data/sample-claim` folder is synthetic and provided for demonstration only.
