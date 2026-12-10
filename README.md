# VeriClaim

VeriClaim is a prototype that triages automobile insurance claims. It receives a claim
folder, validates it, extracts structured evidence from the claim form, the damage images
and the repair estimate, retrieves the applicable policy clauses, computes an explainable
fraud-risk score and produces a decision: covered, not covered, or routed to a human
reviewer. Every statement in a decision cites an evidence identifier that exists in the
claim's evidence store; a citation that cannot be verified invalidates the decision and
the decision is regenerated.

Built for the HackShield Graduate Hackathon 2026 — Data & AI (AXA GBS Morocco). All
shipped data is synthetic.

## Architecture

```
 claim folder (form + images + documents)
        │
        ▼
  validation ──── typed issues (invalid_input · low_quality · extraction_failed)
        │
        ▼
  orchestrator (pure code: stages · retries · error states)
        │
        ├──────────────┬────────────────────┐
        ▼              ▼                    ▼
   form agent     document agent       image agent
        │              │                    │
        └──────────────┴─────────┬──────────┘
                                 ▼
                          evidence store
                                 │
              ┌──────────────────┼──────────────────┐
              ▼                  ▼                  ▼
       consistency audit   clause retrieval    fraud scoring
              │                  │                  │
              └──────────────────┴─────────┬────────┘
                                           ▼
                               blind arbiter (evidence only)
                                           ▼
                         decision + citations + letter draft
```

Three principles drive the design:

- **The coordinator is code.** The orchestrator decides stages, retries and error states.
  A language model never chooses which control steps run.
- **The arbiter is blind.** The decision layer only receives the structured evidence
  store and retrieved clauses — never the raw files. A test runs the arbiter with every
  raw attachment removed from disk to prove the decision does not depend on them.
- **Citations are checked before they are emitted.** A decision citing an identifier that
  does not exist in the evidence store is rejected, counted, and regenerated.

## Evidence store and decision output

Each specialist writes typed evidence entries. The store validates against the contract
in `contracts/evidence-store.schema.json`:

```json
{
  "evidence_id": "ev-pdf-estimate-amount",
  "source_type": "pdf",
  "source_ref": "repair-estimate.txt#Montant total TTC",
  "claim": "Le devis de reparation indique un montant de 1850 EUR TTC.",
  "confidence": 0.99,
  "attributes": { "amount_eur": 1850 }
}
```

The decision output contains the claim id, decision, route, fraud score with a per-signal
breakdown, eligible amount, citations, confidence and explanation. The reference output
is `results/example-decision.json`.

## Failure handling

Five typed states are recognised: `invalid_input`, `low_quality`, `extraction_failed`,
`citation_invalid` and `needs_human_review`. Missing evidence is never treated as fraud:
per the policy clause C-03 it routes the claim to human review with the missing item
recorded in the consistency report. An unreadable image or document is reported as an
issue and the pipeline keeps going; it never aborts the whole claim.

## Quickstart

Requires Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Run the bundled demonstration claim:

```bash
vericlaim run data/sample-claim --out results/example-decision.json
```

Run the four synthetic cases and refresh the metrics:

```bash
vericlaim eval --suite synthetic
```

Serve the HTTP API and the review portal:

```bash
vericlaim serve --port 8000
vericlaim demo
```

Without a language-model key the pipeline stays fully functional: the arbiter switches
to its deterministic fallback. That behaviour is covered by the test suite.

## Repository layout

```
src/vericlaim/contracts    typed models (claim folder, evidence store, decision)
src/vericlaim/ingest       folder loading and validation
src/vericlaim/agents       specialists that produce evidence
src/vericlaim/reasoning    clause retrieval and citation validation
src/vericlaim/fraud        fraud signals and aggregation
src/vericlaim/decision     arbiter, routing and letter drafting
src/vericlaim/evaluation   test harness and metrics
tests/                     automated tests
data/                      synthetic claim pack and dataset instructions
results/                   committed decision outputs and metrics
```

## Data

The repository ships a synthetic claim pack (`data/sample-claim`,
`data/synthetic-dataset`) with four complete cases, fictional policies and a synthetic
policy contract. The recommended vehicle-damage dataset for image-model evaluation is
VehiDE (Apache 2.0); download instructions are in `data/vehide/README.md`. Dataset files
are never committed.

No personal data is used. All names, identifiers, amounts and events in the shipped data
are fictional.

## Optional services

The pipeline runs fully offline. A language-model provider can be configured through
`LLM_API_KEY`, `LLM_MODEL` and `LLM_BASE_URL`; without it the arbiter falls back to its
deterministic decision path and the extraction stages keep working. Optional extras:
`[vision]` for zero-shot photo assessment, `[dense]` for dense clause reranking and
`[demo]` for the review portal.

## Limitations

- Scanned PDFs without a text layer are not OCR-processed; they are reported as
  `extraction_failed`.
- Audio statements are outside the prototype's scope; an audio attachment is reported as
  an unsupported type.
- The fraud score is a review prior, not a proof of fraud. It ranks cases for human
  attention and is never presented as a certain conclusion.
- Vehicle-photo assessment outside the synthetic drawings uses a zero-shot detector on a
  CPU; its evaluation is bounded by the subset described in the report.

## Privacy

All demonstration data is synthetic. Never place real customer data in a claim folder.
