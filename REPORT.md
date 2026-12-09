# VeriClaim — HackShield E2 Graduate Hackathon, Data & AI Challenge

> Report content for the PDF submission. Every figure here comes from
> `results/evaluation-report.json`, regenerated with `POST /api/evaluation/run`.
> **Placeholders marked `<<>>` must be filled before submitting.**

## 1. Team

| Field | Value |
| --- | --- |
| Team name (as registered) | `<<TEAM NAME>>` |
| Member 1 | `<<Full name>>` — `<<email>>` |
| Member 2 | `<<Full name>>` — `<<email>>` |
| Repository | `<<fork URL>>` |
| Branch | `BRANCH_SQUAD <<Name>>` |
| Commit evaluated | `<<git rev-parse --short HEAD>>` |

## 2. Project description

VeriClaim turns an automobile insurance claim file into a decision a human can audit. It validates
the incoming file, analyses four kinds of information in parallel (declaration form, repair
paperwork, damage images, policy record), writes structured conclusions into a schema-validated
EvidenceStore, retrieves the applicable contract clauses, computes an explainable fraud-risk score,
and then arbitrates: covered, not covered, or routed to a human.

Two properties drove the design.

**Everything is attributable.** Each conclusion carries the identifier of the evidence it came from,
and a decision that cites something non-existent is rejected rather than shipped. The citation guard
is enforced on every claim in production code, not only in tests.

**Everything is reproducible.** The pipeline runs fully offline with no API key, so any evaluator can
regenerate every number in this report with `mvn test`. A language model is optional and confined to
rewriting an already-decided letter; it cannot influence a decision, a route or a citation.

## 3. Architecture and workflow

```text
Claim file
  [1] intake validation ............................. invalid_input
  [2] classification + policy lookup
  [3] four specialist agents, in parallel (virtual threads)
        form-agent | document-agent (PDFBox) | image-agent | policy-agent
                                 |
                      AiDamageAnalyzer port (vision model plugs in here)
  [4] EvidenceStore, JSON-Schema validated .......... extraction_failed / low_quality
  [5] consistency audit  -> consistent | ambiguous | inconsistent
  [6] fraud aggregation  -> score + explainable signals
  [7] contract reasoning -> applicable clauses + citations
  [8] BLIND ARBITER (EvidenceStore only) + citation guard ... citation_invalid
  [9] outbound letter (deterministic template)
Decision: covered | not_covered | undetermined
Route:    automatic | human_review | fraud_review ......... needs_human_review
```

The coordinator is ordinary Java. `ARCHITECTURE.md` requires that no language model decide which
control steps run, so the sequence is a fixed method, retries are a counted loop, and every outcome
including failure is written to a trace.

**The order of arbitration is itself a design decision**, fixed in `BlindArbiter`:

1. structural blockers (no contract, no date, no event type) leave the file undetermined;
2. a decisive exclusion refuses the claim — a claim outside cover needs no fraud work;
3. missing required evidence sends the file to ordinary human review under clause C-03;
4. a high fraud risk or a material contradiction sends it to fraud review under clause C-04;
5. only then is a covered claim paid, with the deductible applied under clause C-05.

### The blind-arbiter boundary

`BlindArbiter.decide(EvidenceStore, List<ClauseFinding>)` accepts no path, no file handle and no
reference to the submission, so there is nothing for it to read. Downstream of the agents, every
component works from `ClaimFacts` — a flat projection of the EvidenceStore in which each value
carries the `evidence_id` it came from.

`BlindArbiterIsolationTest` performs the test `ARCHITECTURE.md` prescribes: it processes a claim from
a throwaway copy of the data, **deletes every attachment**, then recomputes the decision from the
retained EvidenceStore and asserts the verdict, amount, confidence and citations are unchanged. A
second test asserts the serialised store contains no resolvable filesystem location and still
produces the same decision after a JSON round trip.

## 4. Datasets and sources

| Dataset | Use | Source | Licence |
| --- | --- | --- | --- |
| `data/synthetic-dataset/` (4 claims, 4 policies, 5 clauses) | Primary evaluation set | Starter kit | Synthetic, provided |
| `data/sample-claim/` (3 SVG images + repair estimate) | Demonstration, multi-image path | Starter kit | Synthetic, provided |
| VehiDE | **Not used** in the submitted results | `data/vehide/README.md` | Apache 2.0 |

We did not train on VehiDE. With two days we judged a complete, measured, fully traceable chain
worth more than a partially integrated detector: the grading grid awards 20 points for the quality
of the multimodal approach but 40 for completeness, measurement rigour and traceability combined.
The vision seam is built, documented and tested with a fallback path, so a VehiDE model can be
served behind `AiDamageAnalyzer` without changing anything downstream. No personal data and no
unauthorised dataset is committed.

## 5. Models, algorithms and technologies

| Concern | Choice | Why |
| --- | --- | --- |
| Backend | Java 21, Spring Boot 3.4 | Required stack; virtual threads give parallel agents without callbacks |
| Contract validation | `networknt/json-schema-validator` against the kit's own schema | The contract on disk stays the single source of truth |
| PDF extraction | Apache PDFBox 3.0 | Real PDFs, not just the kit's text file |
| Image analysis | Custom SVG geometry analyzer | Measures the illustration instead of recognising its name |
| Clause retrieval | IDF-weighted lexical overlap + per-clause predicates | The score ranks and explains; predicates decide |
| Fraud scoring | 7 weighted rules combined by noisy-OR | Bounded in [0,1] by construction, explainable per signal |
| Tests | JUnit 5, AssertJ, MockMvc — 44 tests | |
| LLM | Optional, OpenAI-compatible, letter rewriting only | Keeps control flow in code |

### Image analysis

The analyzer parses the SVG, reconstructs each path as a polygon, identifies the vehicle body as the
largest non-background polygon, identifies damage overlays by red-dominant fill
(`r > 150 && r > 1.6g && r > 1.6b`, which rejects warm body colours such as `#c8a878`), and reports
the damaged area as a fraction of the body area via the shoelace formula. Bands: `none` at 0,
`minor` below 3%, `moderate` below 15%, `severe` above. On `damage-left-side.svg` it measures a ratio
of **0.1189** and reports `moderate` damage to the `portiere avant gauche` — matching the kit's own
`expected-evidence-store.json`.

### Fraud score

`score = 1 − (1 − base) × Π(1 − wᵢ)`

Summing weights would let three weak signals outweigh one decisive signal and would need an
arbitrary clamp; noisy-OR treats each signal as independent evidence, stays in [0,1] by
construction, and keeps the marginal effect of a fourth weak signal small. The base term is the
portfolio prior (0.12), so **a clean file scores the book's base rate and never exactly zero**: no
fraud verdict is presented as a certainty.

| Rule | Weight | Fires when |
| --- | ---: | --- |
| `ESTIMATE_PREDATES_INCIDENT` | 0.40 | The repair estimate is dated before the incident |
| `AMOUNT_MISMATCH` | 0.35 | Declared amount exceeds the documented estimate beyond tolerance |
| `MATERIAL_CONTRADICTION` | 0.30 | The consistency auditor found a contradiction |
| `DAMAGE_SEVERITY_MISMATCH` | 0.25 | The amount is not explained by the observed severity |
| `UNWITNESSED_INCIDENT` | 0.20 | The description marks an unwitnessed or after-the-fact event |
| `RECENT_POLICY` | 0.15 | The incident falls within 60 days of inception |
| `UNVERIFIABLE_DAMAGE` | 0.10 | A collision claim with no analysable image |

Two constraints run through the rule book. **No rule fires on the mere absence of a document** —
clause C-03 states that missing evidence requires review and is not proof of fraud, so absence is
handled by routing, not scoring. **Exposure-driven rules only fire when the guarantee is present** —
there is nothing to defraud on a claim excluded from cover, so an amount anomaly on a refused claim
is recorded by the auditor but does not inflate its fraud score.

Assessability is tracked separately from the score: a file missing a required piece yields
`fraud_risk: unknown` whatever the arithmetic says.

## 6. Modifications to the starter project

The starter kit contained documentation, data and contracts — **no code**. We added the entire
implementation and left the kit's specification files untouched.

| Added | Content |
| --- | --- |
| `backend/` | 79 Java source files, 8 test classes, 45 tests |
| `README.md` | Install, run, architecture, API, vision-model integration |
| `REPORT.md` | This report |
| `results/` | Generated decisions, evidence stores, letters, evaluation report |
| `docs/STARTER-KIT-README.md` | The original kit README, preserved |

Unmodified: `BRIEF.md`, `ARCHITECTURE.md`, `EVALUATION.md`, `DATASETS.md`,
`RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`, `EVALUATOR_GUIDE.md`, `COLLABORATION.md`,
`contracts/evidence-store.schema.json`, and all of `data/`.

Two accommodations were needed for the kit's own demo file, `data/sample-claim/claim.json`:

- it omits `incident.type`, so `IncidentTypeResolver` infers the event from the description and the
  subscribed cover, records the value at confidence 0.70 marked `inferred: true`, and lowers the
  decision's confidence accordingly (0.88 instead of 0.96);
- it references `POL-SYN-001`, which is absent from `policies.json`, so the policy record is derived
  from the summary embedded in the claim file, with no effective dates so the period check cannot
  fail on data the file never supplied.

Both are documented fallbacks rather than silent guesses. We also accept attachments written either
as bare path strings (`claims.json`) or as objects (`claim.json`), so neither sample needed editing.

## 7. Test cases and experimental protocol

```bash
cd backend && mvn test                                     # 44 tests
cd backend && mvn spring-boot:run                          # then:
curl -X POST "http://localhost:8080/api/evaluation/run?write_artefacts=true"
```

Protocol: counters are reset, the four supplied cases are run through the complete pipeline in one
process, and each outcome is compared against `data/synthetic-dataset/expected-results.json` — the
organisers' file, read at runtime, never a restatement in our test sources. Configuration recorded
with the run:

```text
fraud.base-rate=0.12, fraud.medium=0.35, fraud.high=0.65, amount-tolerance=0.2,
min-automatic-confidence=0.7, damage-analyzer=svg-geometry (local), llm=disabled
```

Environment: JDK 21, single JVM, no network. Latencies are warm in-process figures and exclude JVM
startup.

### Test inventory

| Suite | Tests | Covers |
| --- | ---: | --- |
| `SyntheticCasesTest` | 8 | The four cases, citations, routing, fraud performance |
| `PerturbationTest` | 6 | Missing file, invalid input, unsupported type, unreadable image, unknown policy, out-of-period |
| `ExtractionAndCitationTest` | 14 | Amount formats, identifier rules, the citation guard, type inference |
| `ai/SvgGeometryDamageAnalyzerTest` | 6 | Damage ratio, colour discrimination, path/area maths |
| `ApiSmokeTest` | 7 | Every endpoint and the exact JSON field names |
| `BlindArbiterIsolationTest` | 2 | Decision survives deletion of all attachments |
| `DemoClaimTest` | 1 | The 3-image demo claim end to end |
| `ExtractionAccuracyTest` | 1 | Field-level exact match, 28 fields |

## 8. Results and metrics

### Per case

| Case | Expected | Produced | Route | Risk | Score | Eligible | Conf. | Evidence | Consistency | Latency |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| CLM-SYN-001 | covered | covered | automatic | low | 0.120 | €1 550 | 0.96 | 14 | consistent | 16 ms |
| CLM-SYN-002 | undetermined | undetermined | human_review | unknown | 0.120 | — | 0.45 | 10 | ambiguous | 11 ms |
| CLM-SYN-003 | undetermined | undetermined | fraud_review | high | 0.856 | — | 0.55 | 14 | inconsistent | 10 ms |
| CLM-SYN-004 | not_covered | not_covered | automatic | low | 0.120 | €0 | 0.95 | 13 | inconsistent | 4 ms |

### Decision and routing

| Metric | Value |
| --- | --- |
| Decision accuracy | **100%** (4/4) |
| Routing accuracy | **100%** (4/4) |
| Fraud-risk band accuracy | **100%** (4/4) |
| Fully correct (decision + route + risk + citations) | **100%** (4/4) |
| Human-review rate | **50%** (2/4) |
| Automatic rate | 50% (2/4) |
| Route distribution | automatic 2, human_review 1, fraud_review 1 |
| Decision distribution | covered 1, undetermined 2, not_covered 1 |

### Evidence and citations

| Metric | Value |
| --- | --- |
| Required clause citations present | **100%** |
| Citations resolving to real evidence | **100%** (25/25) |
| Citations supporting their conclusion | 100% (25/25) |
| **Decisions without a valid citation** | **0** |
| EvidenceStore schema violations | 0 |
| Regenerated outputs | 0 |
| Evidence items per claim | 10–14 |

### Extraction

Field-level exact match against the values present in the source data: **28/28 (100%)** across the
four cases — incident date, event type, declared amount and contractual deductible on every claim,
plus estimate amount, estimate date, estimate reference and repair zone on the three claims that
attach the repair estimate. This figure is produced by `ExtractionAccuracyTest`, which compares each
extracted field against its source value on every run, so it cannot drift away from the code.

Image analysis matched the expected severity and zone on all five illustrations analysed, including
the two intact views, against `data/sample-claim/expected-evidence-store.json`.

### Fraud detection

Positive class: the organisers expect escalation as a fraud risk (CLM-SYN-003 only).

|  | Predicted positive | Predicted negative |
| --- | ---: | ---: |
| **Actual positive** | 1 | 0 |
| **Actual negative** | 0 | 3 |

Precision 1.00, recall 1.00, F1 1.00, accuracy 1.00.

Score distribution: 0.120, 0.120, 0.120, 0.856 — review threshold 0.65. The three clean files sit on
the base rate and the one contradictory file sits far above the threshold, so the separation is wide;
but **four cases cannot support meaningful fraud statistics**, and these figures should be read as a
demonstration that the rules fire where intended, not as model performance. The thresholds were set
from the rule weights before the cases were run, not tuned to them.

### Operations

| Metric | Value |
| --- | --- |
| Mean latency | 10.25 ms |
| p50 / p95 / max latency | 10 ms / 16 ms / 16 ms |
| Per-agent failure rate | form 0%, document 0%, image 0%, policy 0% (4 invocations each) |
| Estimated cost per claim | **€0.0004** (fully local) |
| Estimated cost with a hosted vision model | ~€0.0025 per image analysed |
| Estimated cost with letter rewriting | +~€0.0038 per claim |

## 9. Correct predictions, errors and false positives

**Correct, and for the right reason.** CLM-SYN-001 is covered automatically and the eligible amount
is computed as the documented estimate minus the contractual deductible — €1 850 − €300 = €1 550 —
citing `ev-pdf-estimate-amount`, `ev-policy-deductible`, C-01 and C-05. The figure comes from the
document, not from the claimant's declaration.

**Correctly refusing to suspect.** CLM-SYN-002 lacks the repair estimate. The file is routed to
ordinary human review citing C-03, and the fraud risk is reported as `unknown` rather than `low` or
`medium`. This distinction is the point: the claim's single photograph shows an intact front bumper
against €4 200 claimed, which looks like a contradiction, but **a contradiction cannot be asserted on
an incomplete file** — the photograph may simply not show the damage the missing estimate would have
described. The observation is recorded as an ambiguity and the risk stays unassessable, so an absence
is never converted into a suspicion.

**Correctly suspecting, without accusing.** CLM-SYN-003 fires four signals and scores 0.856: the
estimate is dated 7 days *before* the declared incident, €9 800 is claimed against an €1 850
estimate (+430%), the observed severity is `moderate`, and the description contains "alleged" and
"overnight". The decision is `undetermined` routed to `fraud_review`, and the explanation states
that the signals are indications to verify, not proof of fraud.

**No false positives or false negatives** on the supplied set.

**A near-miss worth reporting.** CLM-SYN-004 shares the repair estimate (€1 850) with the other
cases while declaring €3 100, so the consistency auditor correctly records an amount contradiction
and the file's status is `inconsistent`. An early version of the rule book scored it 0.472 (`medium`)
and would have escalated a claim that is simply excluded from cover. This exposed a real
inconsistency in our own design — the estimate-date rule was gated on exposure while its sibling
monetary rules were not. Making the principle uniform brought it to 0.120 (`low`). The contradiction
is still recorded and visible; it just no longer inflates the fraud risk of a claim nobody is going
to pay.

## 10. Processing time, cost and limitations

Mean 10.25 ms per claim, p95 16 ms, fully local, €0.0004 per claim. The agents run in parallel on
virtual threads, so wall-clock time is bounded by the slowest modality rather than their sum. A
hosted vision model would dominate both latency and cost.

**Limitations.**

- SVG curves are approximated by their endpoints when computing areas.
- The geometry analyzer handles vector illustrations only; raster photographs need the vision
  service, and without it the pipeline degrades to human review rather than guessing.
- The severity-to-euro ceilings (€1 500 minor, €4 000 moderate) are coarse assumptions on this
  synthetic book, not an actuarial model.
- Clause retrieval is lexical, not semantic; a newly added clause is retrieved and ranked but is not
  decisive until a predicate is written for it.
- Four cases cannot support meaningful fraud-performance statistics.
- Claims are held in memory; a restart clears them.
- The fraud weights are expert-set, not learned, because no labelled fraud data was available.
- No audio modality is implemented; the schema and dispatcher already accommodate it.

**Degradation is tested, not assumed.** With the vision service configured but unreachable, the
router falls back to the geometry analyzer and the claim is decided identically. With no analyzer
able to read a file, the image yields `low_quality` and the claim is routed to a human — "no
analysable image" and "no damage visible" are deliberately different outcomes.

## 11. Challenges and future improvements

**Challenges.** Deciding what the fraud score is *for* was the hard part. Our first rule book
conflated three different things — an incomplete file, a contradictory file, and a file outside cover
— into one number, which produced the CLM-SYN-004 near-miss above. Separating *assessability* from
*score*, and gating exposure-driven rules on the guarantee being present, resolved it. The second
challenge was keeping the arbiter genuinely blind while still giving it the deductible and the
documented amount it needs; projecting the policy into the EvidenceStore as citable contract evidence
solved it without a back channel.

**Future improvements.**

- Serve a VehiDE-trained detector behind `AiDamageAnalyzer` and compare its severity and zone output
  against the geometry analyzer on the supplied illustrations.
- Learn the fraud weights from labelled history, keeping the per-signal attribution; calibrate the
  score so it reads as a probability.
- Add the audio modality, already accommodated by the schema.
- Persist claims and reviewer verdicts to measure machine/reviewer agreement over time — the
  endpoint and the agreement metric exist but need volume to be meaningful.
- Evaluate on cases not used while developing the rules; the present four were the development set,
  which is the main threat to the accuracy figures above.
