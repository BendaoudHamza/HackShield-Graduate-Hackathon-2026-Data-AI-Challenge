# VeriClaim — HackShield E2 Data & AI Challenge

Explainable, traceable arbitration of automobile insurance claims.

A claim file goes in; a decision comes out with the evidence it rests on, the contract clauses it
applies, an explainable fraud score, and a step-by-step trace of how it got there. The pipeline runs
**fully offline with no API key**, so any reviewer can reproduce every number in our report.

> The original starter-kit README is preserved at [docs/STARTER-KIT-README.md](docs/STARTER-KIT-README.md).
> `BRIEF.md`, `ARCHITECTURE.md`, `EVALUATION.md`, `DATASETS.md` and `contracts/` are unmodified.

---

## 1. Quick start

Requirements: **JDK 21** and **Maven 3.9+**. Nothing else — no database, no API key, no network.

```bash
cd backend && mvn test
```

That runs the whole suite, including the four supplied synthetic cases. Expect `Tests run: 45, Failures: 0`.

```bash
cd backend && mvn spring-boot:run
```

The API comes up on `http://localhost:8080`. Swagger UI: `http://localhost:8080/swagger-ui.html`.

To produce the measured results and write the artefacts to `results/`:

```bash
curl -X POST "http://localhost:8080/api/evaluation/run?write_artefacts=true"
```

Run it as a jar instead:

```bash
cd backend && mvn -DskipTests package && java -jar target/vericlaim-backend-1.0.0.jar
```

---

## 2. What it does

| Requirement from the brief | Where it lives |
| --- | --- |
| Receive and validate a claim file | `intake/ClaimIntakeValidator` |
| Analyse at least two modalities | `agents/FormAgent`, `DocumentAgent`, `ImageAgent`, `PolicyAgent` |
| Extract and structure evidence | `evidence/EvidenceStoreAssembler` + `contracts/evidence-store.schema.json` |
| Identify applicable policy clauses | `contract/ClauseRepository`, `contract/ContractReasoner` |
| Explainable fraud-risk score | `fraud/FraudRules`, `fraud/FraudAggregator` |
| Covered / not covered / human review | `arbiter/BlindArbiter` |
| Handle missing, contradictory, invalid data | `orchestration/ClaimOrchestrator`, `consistency/ConsistencyAuditor` |
| Demonstration, tests, measurable results | `evaluation/EvaluationService`, `src/test/java`, `results/` |

### Architecture

```text
Claim file
    |
 [1] intake validation ................ invalid_input
    |
 [2] classification + policy lookup
    |
 [3] specialist agents, in parallel (virtual threads)
    |     form-agent   document-agent (PDFBox)   image-agent   policy-agent
    |                                  |
    |                      AiDamageAnalyzer port  <-- the vision model plugs in here
    v
 [4] EvidenceStore ---- JSON-Schema validated ... extraction_failed / low_quality
    |                   (rebuilt once on violation)
 [5] consistency audit  -> consistent | ambiguous | inconsistent
 [6] fraud aggregation  -> score + signals (noisy-OR)
 [7] contract reasoning -> applicable clauses + citations
    |
 [8] BLIND ARBITER  (reads the EvidenceStore and nothing else)
    |                   |
    |            citation guard ....... citation_invalid -> withdraw the verdict
    v
 Decision: covered | not_covered | undetermined
 Route:    automatic | human_review | fraud_review ... needs_human_review
    |
 [9] outbound letter (deterministic template; optional LLM rewrite only)
```

**The coordinator is code.** `ARCHITECTURE.md` requires that no language model decide which control
steps run, so the sequence above is a fixed method, retries are a counted loop, and a model is
reachable from exactly two places: the image agent's analyzer port and the letter rewrite.

### The blind arbiter is blind by construction

`BlindArbiter.decide(EvidenceStore, List<ClauseFinding>)` takes no path, no file handle and no
reference to the submission — there is nothing for it to read. `BlindArbiterIsolationTest` performs
the test `ARCHITECTURE.md` prescribes: it processes a claim from a throwaway copy of the data,
**deletes every attachment**, then recomputes the decision from the retained EvidenceStore and
asserts the verdict, amount, confidence and citations are identical.

### Every citation resolves, or the verdict is withdrawn

`evidence/CitationValidator` checks that each citation names either an `evidence_id` present in the
EvidenceStore or a clause id present in the contract. If any does not, the decision is regenerated;
if it still does not, the verdict is **withdrawn** and the file is routed to a human with
`citation_invalid`. A decision is never shipped citing something that does not exist.

---

## 3. Measured results

All figures below are produced by `POST /api/evaluation/run` and committed to
[`results/evaluation-report.json`](results/evaluation-report.json). Full write-up:
[REPORT.md](REPORT.md).

| Case | Expected | Produced | Route | Fraud risk | Score |
| --- | --- | --- | --- | --- | --- |
| CLM-SYN-001 | covered | **covered** | automatic | low | 0.120 |
| CLM-SYN-002 | undetermined | **undetermined** | human_review | unknown | 0.120 |
| CLM-SYN-003 | undetermined | **undetermined** | fraud_review | high | 0.856 |
| CLM-SYN-004 | not_covered | **not_covered** | automatic | low | 0.120 |

| Metric | Value |
| --- | --- |
| Decision accuracy | 100% (4/4) |
| Routing accuracy | 100% (4/4) |
| Fraud-risk band accuracy | 100% (4/4) |
| Required clause citations present | 100% |
| Citations resolving to real evidence | 100% |
| Decisions without a valid citation | **0** |
| Human-review rate | 50% (2/4) |
| Fraud precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Mean latency per claim | ~10 ms (p95 ~16 ms) |
| Estimated cost per claim | €0.0004 (fully local) |

With four cases these fraud figures are illustrative, not statistically meaningful — stated plainly
in the report rather than presented as model performance.

---

## 4. API

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/claims` | Submit a claim file and run the pipeline |
| `GET` | `/api/claims` | List processed claims |
| `GET` | `/api/claims/{id}` | Full record: intake, evidence, decision, trace |
| `GET` | `/api/claims/{id}/decision` | The decision only |
| `GET` | `/api/claims/{id}/evidence-store` | The EvidenceStore (the arbiter's only input) |
| `GET` | `/api/claims/{id}/trace` | Step-by-step trace with timings |
| `POST` | `/api/claims/synthetic/{id}/run` | Run one supplied synthetic case |
| `POST` | `/api/claims/synthetic/run-all` | Run all four |
| `POST` | `/api/claims/sample/run` | Run the `data/sample-claim` demo (3 images + estimate) |
| `GET` | `/api/review/queue` | Human-review queue, highest fraud score first |
| `POST` | `/api/review/{id}` | Record a reviewer's verdict |
| `GET` | `/api/review/agreement` | Machine/reviewer agreement rate |
| `GET` | `/api/metrics` | Latency, routing, per-agent failures, citations, cost |
| `GET` | `/api/fraud/rules` | The fraud rule book with its weights |
| `GET` | `/api/contract/clauses` | Clauses parsed from the policy wording |
| `GET` | `/api/system` | Active agents, analyzer, schema and contract in use |
| `POST` | `/api/evaluation/run` | Run the measured evaluation |

JSON is `snake_case` throughout, matching `RESULTS_EXPECTATIONS.md`.

---

## 5. Plugging in the vision model

`ai/AiDamageAnalyzer` is the single seam between this pipeline and the vision work. The default
implementation, `SvgGeometryDamageAnalyzer`, does real geometric analysis of the supplied vector
illustrations: it parses the SVG, reconstructs each path as a polygon, identifies the vehicle body as
the largest non-background polygon, identifies damage overlays by red-dominant fill, and reports the
damaged area as a fraction of the body area. Severity bands come from that ratio.
`SvgGeometryDamageAnalyzerTest` asserts this numerically and proves it is not reading file names: a
damaged illustration renamed `totally-intact-vehicle.svg` still reports damage.

To serve a real model (VehiDE), set one property:

```bash
export VERICLAIM_DAMAGE_ANALYZER_URL=http://localhost:8000/analyze
```

The service receives

```json
{ "file_name": "...", "content_type": "image/jpeg", "image_base64": "..." }
```

and must answer

```json
{ "zone": "portiere avant gauche",
  "severity": "moderate",
  "damage_area_ratio": 0.12,
  "confidence": 0.88,
  "model": "vehide-maskrcnn/0.3" }
```

`severity` is one of `none | minor | moderate | severe`. Nothing downstream changes: the
EvidenceStore contract is identical either way, so the arbiter cannot tell which analyzer ran.

**Degradation is tested.** With the service configured but unreachable, the router falls back to the
geometry analyzer and the claim is decided identically; with no analyzer able to read a file, the
image yields `low_quality` and the claim is routed to a human rather than assuming no damage.

An optional LLM (`VERICLAIM_LLM_URL`, OpenAI-compatible) may only rewrite the already-decided
letter. It never sees the decision rules, never chooses a route and never produces a citation.

---

## 6. Configuration

Every tunable lives in `backend/src/main/resources/application.yml` under `vericlaim`, so the report
can state the exact configuration a measurement was taken under.

| Property | Default | Meaning |
| --- | --- | --- |
| `vericlaim.fraud.base-rate` | `0.12` | Portfolio prior; a clean file never scores exactly zero |
| `vericlaim.fraud.medium-threshold` | `0.35` | Medium-risk band |
| `vericlaim.fraud.high-threshold` | `0.65` | At or above this, route to fraud review |
| `vericlaim.fraud.amount-mismatch-tolerance` | `0.20` | Declared-vs-documented gap that counts |
| `vericlaim.decision.min-automatic-confidence` | `0.70` | Below this, a human decides anyway |
| `vericlaim.decision.agent-retries` | `1` | Retries per failing agent |
| `vericlaim.decision.max-regenerations` | `1` | Attempts at a schema-valid, fully cited decision |
| `vericlaim.ai.damage-analyzer-url` | *(blank)* | Vision service; blank keeps everything local |
| `vericlaim.ai.llm-url` | *(blank)* | Optional letter rewriting |

No secret is committed. `LLM_API_KEY` is read from the environment and never logged.

---

## 7. Repository layout

```text
README.md                     This file
REPORT.md                     Report content with the measured results
backend/                      Spring Boot 3.4 / Java 21 backend
  src/main/java/com/hackshield/vericlaim/
    domain/                   Records and the EvidenceStore contract
    intake/                   Claim validation -> invalid_input
    agents/                   Form, document, image and policy specialists
    ai/                       AiDamageAnalyzer port + SVG geometry + HTTP adapters
    facts/                    Flat projection of the EvidenceStore
    evidence/                 Assembly, JSON-Schema validation, citation guard
    contract/                 Clause parsing and hybrid clause retrieval
    consistency/              Contradiction vs ambiguity audit
    fraud/                    Explainable rule book and noisy-OR aggregation
    arbiter/                  The blind arbiter
    orchestration/            Deterministic coordinator
    letter/                   Outbound letter
    metrics/, evaluation/     Measurement and the experimental protocol
    api/                      REST controllers
  src/test/java/              45 tests
data/, contracts/             Starter-kit data and contracts (unmodified)
results/                      Generated: decisions, evidence stores, letters, report
docs/STARTER-KIT-README.md    The original starter-kit README
```

---

## 8. Known limitations

- Curves in SVG paths are approximated by their endpoints when computing areas, which is accurate
  enough for the supplied illustrations but is an approximation.
- The geometry analyzer handles vector illustrations only; raster photographs require the vision
  service, and the pipeline degrades to human review without it rather than guessing.
- The plausibility ceilings mapping severity to a euro amount (€1 500 minor / €4 000 moderate) are
  coarse assumptions on this synthetic book, not an actuarial model.
- Clause retrieval is lexical (IDF-weighted overlap), not semantic; applicability is decided by
  explicit predicates per clause, so a newly added clause is retrieved and ranked but is not treated
  as decisive until a predicate is written for it.
- Four test cases cannot support meaningful fraud-performance statistics.
- Processed claims are held in memory; restarting the service clears them.
