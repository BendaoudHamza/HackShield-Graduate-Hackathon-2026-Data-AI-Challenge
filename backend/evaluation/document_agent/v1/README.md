# Document Agent evaluation, v1

The corpus contains 30 synthetic documents. Results below are development measurements
from a small corpus, not a statistically meaningful accuracy estimate or evidence of
production readiness. The manifest's `heldout` label does not make these cases an
untouched holdout: the split and early outputs were inspected while developing the rules
and annotations.

## Cohorts and scoring

Task 11.6 reports two cohorts using identical document-level inputs and scoring rules:

- **A: all 15 selected documents.** Includes all 15 Gemini API attempts, including the
  provider quota failure on `eval-ambiguous-04`.
- **B: 14 structured responses.** The same selection with only the 14 documents for which
  Gemini returned a validated structured response. The failed quota case is excluded from
  all three strategies in this table.

Scalar field precision is correct extracted scalar values divided by all emitted scalar
values. Recall is correct values divided by annotated expected scalar values. Repair
operation precision and recall are scored separately by operation description. Safe
abstention is the fraction of annotated ambiguous or expected-missing fields left null; it
does not measure whether the system explicitly labelled the field ambiguous. Explicit
ambiguity detection is reported as field-level recall separately. “Deterministic-only
documents” counts executions of the deterministic strategy; “hybrid deterministic
accepts” counts documents accepted by the hybrid quality gate without Gemini fallback.

## A. All 15 documents, provider failure included

| Strategy | Fields P/R/F1 | Total amount | Currency | Date | Reference | Unambiguous total | Operations P/R | Safe abstention | Ambiguity detection recall | Provider behavior |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Deterministic-only | 100% / 67.14% / 80.34% | 10/15 | 10/15 | 10/15 | 10/15 | 9/14 (64.29%) | 100% / 100% | 35/35 (100%) | 7/9 (77.8%) | 15 local; 0 API calls |
| Gemini-only | 100% / 87.14% / 93.13% | 14/15 | 12/15 | 13/15 | 14/15 | 13/14 (92.86%) | 33.3% / 33.3% | 35/35 (100%) | 0/9 (0%) | 15 API attempts; 14 structured responses; 1 quota failure |
| Hybrid, offline replay | 100% / 98.57% / 99.28% | 15/15 | 15/15 | 14/15 | 15/15 | 14/14 (100%) | 100% / 100% | 35/35 (100%) | 7/9 (77.8%) | 4 deterministic gate accepts; 11 logical fallbacks; 4/15 fewer calls (26.67%) |

## B. Fourteen structured Gemini responses

| Strategy | Fields P/R/F1 | Total amount | Currency | Date | Reference | Unambiguous total | Operations P/R | Safe abstention | Ambiguity detection recall | Provider behavior |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Deterministic-only | 100% / 65.15% / 78.90% | 9/14 | 9/14 | 9/14 | 9/14 | 8/13 (61.54%) | 100% / 100% | 32/32 (100%) | 6/8 (75%) | 14 local; 0 API calls |
| Gemini-only, recorded responses | 100% / 92.42% / 96.06% | 14/14 | 11/14 | 13/14 | 14/14 | 13/13 (100%) | 33.3% / 33.3% | 32/32 (100%) | 0/8 (0%) | 14 original API attempts; 14 exact cached replays |
| Hybrid, offline replay | 100% / 98.48% / 99.24% | 14/14 | 14/14 | 13/14 | 14/14 | 13/13 (100%) | 100% / 100% | 32/32 (100%) | 6/8 (75%) | 4 deterministic gate accepts; 10 logical fallbacks; 4/14 fewer calls (28.57%) |

Scalar precision/recall do not include repair operations. Gemini-only had four unsupported
and four missed operations (2/6 operation precision and recall); deterministic and hybrid
each matched 6/6. No unsupported scalar fields were emitted in either cohort.

## Live measurements, replay, and costs

The one live generation run used `gemini-3.5-flash`, a 30-second request timeout, zero
retries, and no fallback model. It made 15 API attempts; 14 produced structured responses
and `eval-ambiguous-04` received a quota exhaustion response. No additional API requests
were made during Task 11.6. The live run's 15-case mean total latency was 9.18 seconds
(p95/max 30.57 seconds). Among the 14 structured responses, mean total latency was 9.82
seconds and mean Gemini-stage latency was 9.74 seconds. No live hybrid latency was
measured; cached replay processing times are offline-only and must not be compared as
live hybrid end-to-end latency.

Provider usage for the 14 structured responses was 14,631 input, 2,976 output, and 14,902
thinking tokens. Hybrid replay used 12,714 input, 2,061 output, and 10,148 thinking tokens.
Under the 2026-12-11 Standard paid-tier assumption ($1.50 per million input tokens and $9
per million output tokens including thinking), equivalent extraction cost is estimated at
$0.18285 for Gemini-only and $0.12895 for hybrid replay, a 29.48% estimate. Actual billed
cost is unknown; usage may have been free-tier. Semantic attachment-classification costs
are outside these document-extraction measurements.

Replay verifies each row's model, prompt, Pydantic schema, extracted text, attachment MIME
type and attachment-byte hash. The Gemini client source matched the pre-live frozen source;
its generation config uses `application/json` and the Gemini-adapted `DocumentFields`
schema, with no explicit sampling parameters. Timeout/retry settings remain 30 seconds/0.
All 14 structured responses replayed with matching fingerprints. The quota failure also
matched its fingerprint and remains included in cohort A. No case was marked not evaluated.
See `results/task116-replay-verification.json` and the per-document result files for
fingerprints and statuses.

Earlier pre-correction outputs are retained under `results/development-pre-semantics-audit*`.
Task 11.6 produced fresh `task116-*.json` and `.csv` files; it did not overwrite the Task
11.5 live measurements. The corrected annotations and extraction results remain
development data because the partition was inspected.

## Reproduction

Offline deterministic baseline:

```sh
python backend/scripts/evaluate_document_agent.py --strategy deterministic --split heldout
```

Live provider evaluation requires explicit authorization, `--allow-live`, and a positive
`--max-live-requests` cap. Offline replay accepts a previously recorded Gemini-only JSON
file and performs no provider calls. Replay checks per-document input and ground-truth
hashes, then validates the exact request fingerprint before using a cached output. A
request mismatch is marked `not_evaluated` and excluded from aggregate scoring.
