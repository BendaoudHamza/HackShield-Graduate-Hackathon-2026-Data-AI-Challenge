# Defence Q&A

These are short answers to the five defence questions in [SUBMISSION.md](../SUBMISSION.md). Each
answer points to the code or test that proves it. All numbers come from
[results/metrics.md](../results/metrics.md) and [results/vision/](../results/vision/).

## 1. Which part is deterministic, and which is probabilistic?

**Only the YOLO11s damage detector is probabilistic.** It is a learned model applied to raster
photos, with a confidence threshold of 0.25. Its output enters the pipeline as one `ev-image-*`
evidence per photo, carrying its confidence.

Everything else is deterministic rules and parsers:

- intake;
- the form, document and policy agents;
- the SVG text reader;
- BM25 clause retrieval;
- the consistency audit and the fraud score;
- the arbiter, the validator and the letter templates.

There is **no LLM in the decision path**. The same EvidenceStore always gives the same decision.

**The optional LLM never decides.** When enabled (`--llm`, off by default), a local Qwen2.5 3B
([vericlaim/writer.py](../vericlaim/writer.py)) only **rewrites the final decision** into plain
language, after the arbiter and the citation validator have finished. It sees the decision fields,
the cited evidences and the cited clause texts, nothing else (same blindness as the arbiter). Its
text is checked by a validator (every `[ev-*]` / `[C-0X]` must be a citation of the decision, the
rule's required clauses must appear, every number and date must be in its input, no accusatory
wording, the letter must be marked DRAFT); a rejected text is regenerated with the reasons at most
twice, then the template is kept. It goes only to the optional `explanation_natural` /
`letter_natural` outputs: `decision.explanation`, the route, the amounts, the citations and the
fraud score are identical with the writer on or off
(`tests/test_writer.py::test_decision_is_identical_with_the_writer_on_or_off`).

| Proof | Where |
|---|---|
| The arbiter is a pure function of `(store, clauses)` | [vericlaim/arbiter.py](../vericlaim/arbiter.py) `decide()`; `tests/test_blind_arbiter.py::test_decide_signature_takes_only_store_and_clauses` |
| Only the image agent loads a model, CPU by default | [vericlaim/vision.py](../vericlaim/vision.py) `detect()`, `device()`; `tests/test_vision.py::test_device_defaults_to_cpu` |
| Same input, same decision (a regeneration returns the same draft) | `tests/test_validator.py::test_persistent_fake_citation_forces_human_review` (the same fake citation comes back every time) |
| The hidden-split generator is deterministic | `tests/test_eval.py::test_generator_is_deterministic` |

## 2. How do you prevent the arbiter from using a raw file?

- **By construction.** `decide(store, clauses)` receives only the validated EvidenceStore and the
  contract clauses. It never receives the claim, its paths or a `ClaimInput`.
- **By imports.** The arbiter and its fact extractor (`arbiter.py`, `facts.py`) import no file or
  network module (`os`, `io`, `pathlib`, `json`, `shutil`, `subprocess`, `socket`, …). They also
  import none of the modules that read raw input (intake, agents, evidence loader, config,
  orchestrator, CLI, letter).
- **Errors travel through the store.** Errors raised during processing (missing file, unreadable
  estimate) reach the arbiter only as `store.errors`.

| Proof | Where |
|---|---|
| AST check of imports | `tests/test_blind_arbiter.py::test_arbiter_imports_no_io_or_raw_input_modules` ([tests/test_blind_arbiter.py](../tests/test_blind_arbiter.py) lines 69–74) |
| AST check: no `open`, `read_text`, `read_bytes`, `load_claim`, `exec`, `eval`, `__import__` calls | `tests/test_blind_arbiter.py::test_arbiter_never_opens_files` (lines 76–84) |
| Same decision after deleting every raw file (claims, policies, attachments) and re-deciding from `evidence-store.json` alone | `tests/test_blind_arbiter.py::test_same_decision_with_raw_files_removed` (lines 37–55), on the 4 synthetic cases |
| Live proof in the demo: re-decides from a copy of `evidence-store.json` in an empty temp folder, with every file open blocked; the decision must be identical | "Run the blind arbiter proof" button, [app/streamlit_app.py](../app/streamlit_app.py) lines 447–467; [app/demo.py](../app/demo.py) `no_file_access()` and `blind_arbiter_proof()` lines 355–405; `tests/test_streamlit_app.py::test_blind_arbiter_proof_is_identical_without_file_access` |

## 3. How do you detect an invented citation?

The **citation validator** checks every decision before it leaves the pipeline:

- every `ev-*` citation must exist in the EvidenceStore;
- every `C-0X` must exist in the contract;
- anything else is malformed;
- the clauses required by the rule that fired must be cited (for example, R7 covered must cite
  C-01 and C-05).

If any check fails, the validator does three things:

1. records `citation_invalid`;
2. asks the arbiter to regenerate, up to 2 times;
3. if the draft is still invalid, replaces it with an `undetermined` / `human_review` decision
   that keeps only the valid citations.

A separate metric goes further: it checks that the cited evidence actually supports the
conclusion ([vericlaim/traceability.py](../vericlaim/traceability.py)).

| Proof | Where |
|---|---|
| Validator code | [vericlaim/validator.py](../vericlaim/validator.py): required clauses lines 23–35, `check_citations` lines 59–82, regeneration and forced review lines 85–124 |
| Fake evidence ID rejected | `tests/test_validator.py::test_fake_citation_is_rejected` |
| Unknown clause rejected | `tests/test_validator.py::test_unknown_clause_is_rejected` |
| Missing required clause rejected | `tests/test_validator.py::test_missing_required_clause_is_rejected` |
| Persistent fake citation → 2 regenerations, then forced human review, fake citation removed | `tests/test_validator.py::test_persistent_fake_citation_forces_human_review` |
| Regeneration fixes a bad draft | `tests/test_validator.py::test_regeneration_can_fix_the_draft` |
| Measured | Invalid-citation rate 0.0% on dev, hidden v1 and hidden v2. Cited evidence that exists: 100%. Citations supporting the conclusion: 100% (dev 5/5, v1 70/70, v2 70/70, perturbations 116/116). Regenerations and forced reviews on clean sets: 0 / 0 |

For decisions the regeneration loop matters only in theory: the rule-based arbiter returns the same
draft every time, so a persistent invalid citation ends in forced human review. It matters for the
optional LLM explanation writer, whose texts are checked the same way (invented IDs, missing required
clauses) plus numbers, dates and wording, regenerated with the reasons at most twice, then replaced by
the template (`tests/test_writer.py`; rates in
[results/metrics.md](../results/metrics.md#explanation-writer-optional-llm)).

## 4. Which cases must go to a human?

Every route other than `automatic` goes to a person. From the arbiter rules
([vericlaim/arbiter.py](../vericlaim/arbiter.py)):

| Case | Rule | Route | Clause |
|---|---|---|---|
| Any error state: missing or unreadable file, corrupt image, failed pipeline step, malformed claim | R1 | human review (fraud risk `unknown`) | C-03 |
| Policy period, incident date or coverage cannot be verified (unknown policy, unknown or unmapped incident type) | R3 | human review | C-01 |
| Required evidence missing: incident description; for a collision, an image showing damage and an applicable estimate amount | R4 | human review (fraud risk `unknown`) | C-03 |
| Material contradiction (estimate dated before the incident, declared amount > 1.5 × estimate, declaration before the incident) or fraud score ≥ 0.50 | R5 | **fraud review** | C-01, C-04 |
| Medium fraud risk (0.25–0.50) or ambiguous consistency (minor issues only) | R6 | human review | C-04 |
| Covered, but no applicable estimate to compute the amount | R7 | human review | C-03 |
| Citations still invalid after 2 regenerations | validator | human review, `citation_invalid` | C-03 |
| Arbiter or validator crashed | orchestrator fallback | human review | none (citations stripped) |
| Photo present but no vision model or no `ultralytics` | no image evidence → R4 | human review | C-03 |

Missing evidence is never treated as a fraud signal, and the fraud risk is then `unknown`. Even
an automatic decision only produces a **draft** letter, which must be reviewed before it is sent
([docs/ETHICS.md](ETHICS.md)).

Proof:

- the 4 synthetic cases: `tests/test_cases.py`;
- perturbations: `tests/test_perturbations.py`, plus 116/116 in the evaluation;
- vision unavailable: `tests/test_vision.py::test_missing_model_routes_photo_claim_to_human_review`;
- unknown policy period: `tests/test_cases.py::test_sample_claim_unknown_policy_period_goes_to_human_review`.

On hidden v2, the predicted human-review rate equals the expected one (40.0%), and every expected
`human_review` and `fraud_review` claim was routed correctly (16/16 and 12/12).

## 5. What did you measure, and which errors remain unmeasured?

**Measured** ([results/metrics.md](../results/metrics.md),
[results/vision/](../results/vision/)):

- **Decisions, routes and fraud-risk labels** on dev (5), hidden v1 (70) and hidden v2 (70):
  - v1 with the old extractor: **95.7%** (67/70), the first honest number, frozen;
  - v2: **100%** (70/70), the independent number;
  - the two-round protocol is in [docs/eval-protocol.md](eval-protocol.md).
- **Citations:**
  - invalid-citation rate: 0.0%;
  - cited evidence that exists: 100%;
  - citations supporting the conclusion: 100%.
- **Fraud review:** P / R / F1 100% on v1 and v2 (12 TP, 0 FP, 0 FN, 58 TN each), with a score
  histogram and thresholds.
- **Estimate extraction:** amount, date and zone, per layout family. Amount and date are 100%;
  **zone is 43.8% on v2**.
- **Perturbations:** 9 types, 116 cases, 100% pass, usable state and explanation.
- **Per-agent failure rate under perturbation:** document 21.6%, policy 13.7%, image 10.8%,
  form 0.0%. All are 0% on clean sets.
- **Latency and cost:**
  - pipeline: 5.67 / 8.72 ms per claim (mean / p95), SVG claims;
  - YOLO benchmark: 85.3 / 105.7 ms per photo on CPU (separate single-model benchmark);
  - in the app: ~1.5 s load + ~1.2 s warm-up once, then ~110–150 ms per photo;
  - cost: 0 EUR per claim;
  - the YOLO and app figures were measured while GPU training was running.
- **Vision on 1,162 VehiDE test photos never seen in training:**
  - box level: mAP50 0.476, mAP50-95 0.301;
  - image level: damage-present recall 89.8%;
  - per-class presence F1: 0.63–0.90.

**Unmeasured or unknown:**

- **Accuracy on real claims.** Hidden labels come from templates written against the same
  contract the rules implement (circularity), so 100% shows the rules match the specification,
  not that they generalise.
- **The detector's false-alarm rate on undamaged cars.** The VehiDE test set has no undamaged
  photos.
- **End-to-end accuracy on real photos.** Only 3 photo claims exist, and 2 match the expected
  outcome. PHO-002's small scratch was missed, so it was routed for missing evidence (C-03)
  instead of the severity mismatch (C-04).
- **Whether the photo shows the declared car part.** VehiDE has no part labels; `image_region` is
  a position in the photo, not a part.
- **Body-work estimate on a non-body incident in the new v2 layouts.** The zone is not extracted,
  so this case would not be flagged. No labelled case covers it.
- **Real PDFs, scans (OCR), languages other than French and English.**
- **Fraud indicators against real fraud labels and claim history.** There is no history data;
  only signals from within one claim are used.
- **Late declaration in format B.** Format B has no declaration date.
- **Calibration of the decision confidence.** It is the lowest confidence among the cited
  evidences, not a calibrated probability.
- **Latency without CPU contention.** It has not been measured.

## 6. Why not a bigger model or higher resolution?

We tried both, on the same splits and with the same training script, and evaluated all three on
the same 1,162 test photos with the same CPU timing protocol
([results/vision/model_comparison.json](../results/vision/model_comparison.json)):

| | Test mAP50 | mAP50-95 | CPU per photo (mean / p95) | Size |
|---|---:|---:|---:|---:|
| **YOLO11s @ 640 (shipped)** | 0.476 | **0.301** | **0.103 / 0.120 s** | 19 MB |
| YOLO11s @ 896 | 0.478 | 0.295 | 0.174 / 0.219 s | 19 MB |
| YOLO11m @ 896 | 0.471 | 0.292 | 0.455 / 0.504 s | 40.5 MB |

- **Overall accuracy is the same** (0.471–0.478 mAP50, within 0.007). The bigger model did not help.
- **Higher resolution helps thin damage:** YOLO11s @ 896 gains on cracks (+2.6 mAP50 points),
  punctures (+1.2) and scratches (+1.1); YOLO11m @ 896 is the best on scratches (+3.3).
- **It loses on large damage:** missing part -2.1 to -2.8, broken glass -1.3 to -2.0. Those two
  classes make a photo `severe` in our severity rule, so they matter more to the decision than a
  thin scratch.
- **The shipped model places boxes best** (mAP50-95 0.301) and is **1.7× to 4.4× faster on CPU**,
  where the app runs.
- **So we kept YOLO11s @ 640.** The pipeline reads the image size from the checkpoint, so a better
  model could replace the file without a code change. Small scratches remain the main miss (PHO-002);
  the 896 px runs would help a little there, at a CPU cost.

## Code to show

These are the items the jury asks to see ([RESULTS_EXPECTATIONS.md](../RESULTS_EXPECTATIONS.md),
"Code a examiner").

| Item | File and lines |
|---|---|
| EvidenceStore schema (JSON) | [contracts/evidence-store.schema.json](../contracts/evidence-store.schema.json) lines 1–40 |
| EvidenceStore schema (Pydantic) | [vericlaim/models.py](../vericlaim/models.py) lines 79–127 (`Evidence`, `FraudAssessment`, `Consistency`, `EvidenceStore`) |
| Schema validation | [vericlaim/evidence.py](../vericlaim/evidence.py) lines 29–56 (`validate_store_dict`, `validate_store`), store builder lines 57–88 |
| Validator that rejects a non-existent citation | [vericlaim/validator.py](../vericlaim/validator.py) lines 59–82 (`check_citations`), lines 85–124 (regeneration, forced human review) |
| Orchestrator that handles errors and human review | [vericlaim/orchestrator.py](../vericlaim/orchestrator.py) lines 92–107 (`_Run.step`: a failure becomes an error state), lines 110–213 (`run_claim`: fixed order, late errors pushed into the store, arbiter and validator fallbacks) |
| Errors → human review | [vericlaim/arbiter.py](../vericlaim/arbiter.py) lines 112–125 (R1) and 190–207 (R4) |
| Fraud score and its signals | [vericlaim/fraud.py](../vericlaim/fraud.py) lines 23–63 (weights, `assess`); [vericlaim/facts.py](../vericlaim/facts.py) lines 252–353 (`detect_findings`: each indicator with its evidence IDs), lines 230–236 (`risk_label`); [vericlaim/arbiter.py](../vericlaim/arbiter.py) lines 209–239 (R5 / R6 routing) |
| Tests of the 4 cases | [tests/test_cases.py](../tests/test_cases.py) lines 27–58 (decision, route, risk, required citations, zero invalid citations, non-accusing wording), lines 60–83 (case-specific checks) |
| Tests of perturbations | [tests/test_perturbations.py](../tests/test_perturbations.py) lines 24–99 (dropped or deleted estimate, date outside the period, corrupted estimate, inflated amount, malformed JSON, unknown policy); the evaluation harness in [eval/perturb.py](../eval/perturb.py) |
| Blind arbiter tests | [tests/test_blind_arbiter.py](../tests/test_blind_arbiter.py) |
