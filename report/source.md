# VeriClaim — HackShield Graduate Hackathon 2026 (Data & AI)

**Team:** singularity

| Member | Email |
|---|---|
| ayoub bounader | bne.ayoub@gmail.com |
| ahmed bounadar | ahmedbounader.3@gmail.com |

## 1. Project description

VeriClaim turns an automobile insurance claim folder into an explainable, traceable
decision. The prototype validates an incoming dossier, extracts structured evidence from
the claim form, the repair estimate and the damage images, retrieves the applicable
policy clauses, computes an explainable fraud-risk score and routes the claim to an
automatic decision or to human review. Every decision cites evidence identifiers that
exist in the claim's evidence store; a citation that cannot be verified invalidates the
decision.

All data in this work is synthetic. The system is a research prototype: the insurer
"VeriClaim Mutual" is fictional and no personal data is used.

## 2. Implemented architecture and workflow

The pipeline separates reading from deciding:

1. **Ingestion and validation** — the claim folder is parsed (`claim.json` plus
   attachments), attachments are classified, and structural problems become typed issues
   (`invalid_input`, `low_quality`, `extraction_failed`). Uploaded dossiers pass through
   `intake.py` first: filename and size limits, ZIP-slip and symlink checks, and a check
   that every declared attachment resolves inside the upload root.
2. **Specialist agents** — a form agent, a document agent, an image agent and an audio
   agent run concurrently; each writes typed evidence entries with confidence values
   into the evidence store.
3. **Consistency audit** — chronology, amounts, declared versus detected zones and
   required evidence are checked. Contradictions are critical (claim inconsistent);
   missing evidence is a warning and routes to human review, never to a fraud conclusion.
4. **Contract reasoning** — clauses are parsed from the policy contract; lexical (BM25)
   retrieval with optional dense reranking selects the applicable clauses.
5. **Fraud scoring** — six weighted signals produce a review score between 0 and 1;
   each signal carries its weight, strength and the evidence identifiers it uses.
6. **Blind arbiter** — the decision layer receives only the serialized evidence store,
   the clauses and the computed summaries. A language model may write the narrative; its
   citations are validated (existence, textual support, clause anchoring) and invalid
   proposals are rejected and regenerated. The deterministic rule table is the final
   authority on coverage, routing and eligibility; the arbiter narrative is used only
   when it agrees.
7. **Output** — a decision (covered / not covered / undetermined), a route (automatic /
   human review / fraud review), eligible amount, citations, confidence, a French letter
   draft and per-stage timings. Every outcome is serializable, including unreadable
   folders.

The coordinator is pure Python. The language model never chooses control steps; without
a provider the deterministic fallback runs the full chain.

## 3. Datasets used and sources

- **Synthetic claim pack** shipped with the starter repository
  (`data/sample-claim`, `data/synthetic-dataset`): one demonstration dossier, four
  complete synthetic cases, fictional policies and a synthetic policy contract with five
  clauses. No licence restrictions; all names and events are fictional.
- **VehiDE** (Kaggle, Apache 2.0) is the recommended vehicle-damage dataset. It was
  downloaded locally (11,621 annotated training images, 2,324 validation images; all
  annotated images contain damage regions, so the dataset has no clean class). The
  images are never committed. A 30-image **validation** sample (held out from our
  tuning) was assessed with the optional fine-tuned two-class damage model (Apache-2.0):
  the measured detection rate is **1.00 (30/30)**; the zero-shot fallback detected 0/30
  on the training sample. On the full 400-image validation split, our 7-class detector
  detects **304/400 (76.0 %)** at confidence 0.15 and the public two-class model
  **387/400 (96.8 %)**; both are recorded in `results/vehide-own-model.json` and
  `results/vehide-evaluation.json`.

No personal or customer data is used anywhere in the project.

## 4. Models, algorithms and technologies

- Python 3.12, Pydantic v2 for all contracts, FastAPI for the HTTP surface, Streamlit
  for the review portal, pytest for the test suite (229 tests).
- **Document extraction**: label-driven parser (accent- and case-insensitive) for French
  and English number formats and ISO/day-first dates; PDF text layers via pypdf.
- **Image assessment**: vector drawings are parsed geometrically — alert-coloured
  translucent overlays are detected, their zones inferred from body-relative position and
  their severity graded from the damaged-area ratio (bands 1/4/12 %). Printed labels are
  reconciled with geometry; contradictions lower confidence and are surfaced. Real
  photographs use an optional fine-tuned detector. **We trained our own 7-class YOLO11n**
  on 2,500 VehiDE images (20 epochs, imgsz 320, CPU): mAP50 0.314, mAP50-95 0.183, image
  detection 237/400 (59.3 %) at confidence 0.25 and 304/400 (76.0 %) at the tuned 0.15.
  A public two-class Apache-2.0 model detects damage in
  387/400 (96.8 %) and is kept as the recall default.
- **Audio statements**: Whisper `base` (faster-whisper, CPU) transcribes a French voice
  statement; dates, amounts and damage zones are extracted and cross-checked against the
  form. The demo voice is synthetic TTS; no real recording is used.
- **Detector threshold**: chosen on the validation split; 0.15 is the product default
  (76 % image-level detection on run 1), with 0.10–0.25 documented in
  `docs/vision-error-analysis.md`. A class-balanced 5,000-image/25-epoch run was
  attempted; 4-core CPU throughput (~12 min/epoch) made it infeasible and it is
  documented as a negative result with the lessons and the GPU path.
- **Contract reasoning**: clause registry parsed from Markdown; BM25 retrieval with a
  small multilingual sentence-transformer reranker when the optional extra is installed.
- **Fraud**: transparent weighted-signal aggregation (amount mismatch 0.35, severity vs
  magnitude 0.20, circumstances 0.15, backdating 0.20, reporting delay 0.10, zone
  mismatch 0.20) with base score 0.05 and thresholds 0.30/0.60.
- **Decision**: deterministic rule table with insurance-order precedence (coverage,
  policy window, required evidence, contradictions, fraud band) plus a blind arbiter for
  narrative and citations.

## 5. Modifications made to the starter project

- Added the complete `src/vericlaim/` package (contracts, ingestion, agents, reasoning,
  fraud, decision, evaluation, persistence, API), the `demo/` portal, the test suite and
  the report.
- Extended `.gitignore` for local runtime state, virtual environments and dataset
  downloads; replaced `.env.example` with the variables the prototype reads.
- Rewrote `README.md` to describe the solution, its commands, the evaluation protocol and
  its limitations.
- Added committed results (`results/`) and the evaluation harness that regenerates them.
- Kept the starter documentation (`BRIEF.md`, `ARCHITECTURE.md`, `EVALUATION.md`, ...)
  unchanged; the synthetic data pack is untouched.

## 6. Test cases and experimental protocol

- **Development set**: the four labelled synthetic cases, run end-to-end.
- **Perturbation suite (unseen split for reported numbers)**: missing repair estimate,
  incident outside the policy window, corrupt image, tampered declared amount, malformed
  model output, unavailable model provider. Each perturbation states its expected
  behaviour and the harness records whether it was met.
- Thresholds and weights are fixed in code before the run; the score bands and the
  citation rules are documented in the source.
- Automated tests cover contracts, parsing, image geometry, consistency, retrieval,
  citation validation, fraud, routing, blindness (decision unchanged with raw files
  deleted), the pipeline and the metrics.

## 7. Results and evaluation of metrics

Synthetic pack (from `results/METRICS.md`):

| Case | Decision | Route | Fraud score | Citations valid | Expected match |
|---|---|---|---|---|---|
| CLM-SYN-001 | covered | automatic | 0.0500 | yes | yes |
| CLM-SYN-002 | undetermined | human_review | 0.0500 | yes | yes |
| CLM-SYN-003 | undetermined | fraud_review | 0.6439 | yes | yes |
| CLM-SYN-004 | not_covered | automatic | 0.0500 | yes | yes |

- Decision accuracy: 1.00 (4/4).
- Automatic precision: 1.00; review recall: 1.00.
- Abstention (human or fraud review) rate: 0.50.
- Decisions with an invalid citation: 0; citation existence rate: 1.00.
- Fraud at the 0.60 review threshold: TP=1, FP=0, TN=2, FN=0, one case excluded
  (insufficient data); precision = recall = F1 = 1.00 on this small pack.
- Extraction accuracy: estimate amount 3/3, estimate date 3/3.
- Latency: mean 5.58 ms, p95 10.66 ms per claim (offline, no provider call).
- VehiDE photo results: our own 7-class detector (YOLO11n, 2,500 training images,
  20 epochs, CPU) reaches **mAP50 0.314 / mAP50-95 0.183** and detects damage in
  **304/400 validation images (76.0 %)** at the tuned confidence 0.15; the public
  two-class Apache-2.0 model detects **387/400 (96.8 %)** on the same split but
  distinguishes only dents and scratches.
- Held-out benchmark: 40 generated claims (8 scenarios × 5), decision accuracy 1.00,
  route accuracy 1.00, 0 unsafe automatic payments, 0 invalid citations.
- Audio: the synthetic French voice statement is transcribed correctly (base Whisper) and
  the extracted facts (date, amount, zone) match the form; the audio claim is covered with
  eligible amount 1550 EUR.

All nine perturbations met their expectations (including the scanned estimate, prompt injection and out-of-domain claim).

## 8. Examples of correct predictions, errors and false positives

- **Correct**: CLM-SYN-001 → covered, eligible 1550 EUR (estimate 1850 minus franchise
  300), citing C-01 and C-05 and the estimate evidence.
- **Correct review routing**: CLM-SYN-002 → human review, citing C-03; missing evidence is
  reported as a warning and never converted into a fraud signal.
- **Correct fraud routing**: CLM-SYN-003 → fraud review with score 0.6439 (amount mismatch
  0.284, severity contradiction 0.160, unverifiable circumstances 0.150, base 0.050),
  citing C-04. The explanation states explicitly that no fraud conclusion is drawn.
- **Correct exclusion**: CLM-SYN-004 → not covered, citing C-02; the coverage rule takes
  precedence over late-estimate contradictions present in the reused estimate file.
- **Errors and false positives**: none on this pack. The estimator is intentionally
  conservative: a false positive would send a legitimate claim to review, which the
  protocol treats as a routing cost, not an accusation. The small pack cannot estimate a
  false-positive rate with statistical meaning; this is stated as a limitation.
- **Measured real-photo behaviour**: our 7-class detector reaches mAP50 0.314 and detects
  damage in 76 % of validation images at the tuned threshold; the public two-class model
  reaches 96.8 % image-level detection but only recognises dents and scratches. Neither
  localises zones, so real photos cannot catch wrong-side contradictions.
  The zero-shot fallback detected nothing, which is why fine-tuned weights are the
  recommended photo path; a multi-class detector with part localisation is the next step.

## 9. Fraud-detection performance

Measured on four cases: precision 1.00, recall 1.00, F1 1.00 at the 0.60 threshold
(one positive, two negatives, one excluded). The score distribution is
`[0.05, 0.05, 0.6439, 0.05]`. These numbers demonstrate that the mechanism discriminates
the labelled positive; they do not establish generalisation. The design explicitly never
presents a score as proof of fraud, and the fallback thresholds and weights are documented
in the code.

## 10. Decision accuracy and human-review rate

Decision accuracy 1.00 on the four reference cases; 50 % of cases were abstained to human
or fraud review (the two cases where the dataset expects review). Automatic precision and
review recall are both 1.00. Every decision carried zero invalid citations.

## 11. Processing time, estimated cost and limitations

- Latency: mean 5.58 ms, p95 10.66 ms per claim offline (image work on vector drawings;
  real-photo detection is bounded by a 20 s timeout and cached by content hash).
- Cost: 0 EUR offline. With a provider, cost is computed from prompt/completion tokens
  and the provider price; the LLM path is optional and validated identically to the
  fallback.
- Limitations: no OCR for fully scanned multi-page PDFs beyond rendered pages; audio is
  French-only and its demo is synthetic TTS (no real recordings); fraud metrics measured
  on a tiny pack; our own photo detector has modest recall (76 % at the tuned threshold)
  and no zone localisation; the API and portal accept uploads but remain local, with no
  authentication or retention policy.

## 12. Challenges encountered and future improvements

Challenges: keeping the arbiter genuinely blind while still producing useful narratives;
making the demonstration images analyzable without heavy vision infrastructure (solved by
geometric parsing plus optional zero-shot detection); guaranteeing expected outcomes
without overfitting prompt behaviour (solved by making the deterministic rule table the
authority and using the model only for validated narrative); reconciling reused synthetic
documents whose dates and amounts legitimately contradict later cases (solved by
coverage-first routing).

Future improvements: OCR for every scanned page, real recorded audio statements with
speaker checks, a calibrated fraud model trained on a public tabular dataset, a stronger
detector trained on more images, epochs and classes with part segmentation for zone
localisation, and an authenticated multi-tenant intake with retention controls.

## 13. Demonstration

`vericlaim demo` opens a four-mode portal: **Démonstration** (select a dossier, apply a
perturbation), **Déposer un dossier** (upload one claim or a ZIP batch, inspect the result,
download the decision, letter, evidence CSV and audit bundle), **Évaluation** (committed
metrics and the 40-claim benchmark) and **File de revue** (record a reviewer decision).
`vericlaim eval` reproduces the results above in one command.
