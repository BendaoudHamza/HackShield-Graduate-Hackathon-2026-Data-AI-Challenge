# Responsible AI

VeriClaim makes draft decisions about people's insurance claims. This page explains how the
prototype avoids harming them, and where it still could. Privacy details for VehiDE photos are in
[privacy.md](privacy.md).

## 1. Fraud is never presented as proof

- **What the output is.** The fraud output is a **risk score** with named **risk indicators**.
  Each indicator lists the evidence IDs behind it. The score is a weighted sum of simple,
  explainable checks ([vericlaim/fraud.py](../vericlaim/fraud.py)), not a verdict about the
  claimant.
- **Wording rules:**
  - every signal description starts with "Risk indicator:";
  - the fraud-review and human-review explanations end with "These are risk indicators only, not a
    conclusion about the claimant." ([vericlaim/arbiter.py](../vericlaim/arbiter.py));
  - draft letters use neutral wording and never accuse ([vericlaim/letter.py](../vericlaim/letter.py));
  - `tests/test_cases.py::test_wording_never_accuses` checks the outputs of the 4 synthetic cases
    against a list of accusing words.
- **What a high score leads to.** A high score never leads to an automatic refusal. It routes the
  claim to **fraud review by a person** (R5), with the decision `undetermined`.
- **Missing evidence is not a fraud signal.** When required evidence is missing, the risk is
  `unknown`, not high.
- **In the demo.** The app shows next to the score: "Fraud signals are risk indicators, not proof
  of fraud. A high score routes the claim to a human."

## 2. Human in the loop

The system automates only clear-cut cases. These go to a person, with the reason and the clause
that applies (full list in [DEFENCE.md](DEFENCE.md#4-which-cases-must-go-to-a-human)):

- any processing error, missing file or unreadable document (C-03);
- a policy period or coverage that cannot be verified (C-01);
- missing required evidence (C-03);
- a medium fraud risk or minor inconsistencies (C-04);
- material contradictions or a high fraud risk: fraud review (C-01, C-04);
- a decision whose citations stay invalid after 2 regenerations;
- a photo that cannot be analysed because the vision model is unavailable.

The reason is always the same: when the evidence does not support a confident outcome, a person
decides. The system never decides against the claimant because of a gap in its own processing.

On hidden v2, 40% of claims go to a person (human or fraud review). That rate matches the
expected labels exactly.

## 3. Privacy

- **Synthetic data only.** Every claim, form, policy and estimate in the repository is
  synthetic: no real people, vehicles, addresses or signatures.
- **VehiDE photos are never committed.** They are used only for training, testing and the 3 demo
  photo claims, from a local download.
- **Plate stamps are blurred.** Each VehiDE photo has a stamp with the inspector's login, the
  licence plate and a timestamp. It is blurred before any photo is shown in the app or written as
  an annotated copy. The detector reads the original pixels, so results are unchanged. Details,
  region and tests: [privacy.md](privacy.md).
- **Ultralytics training mosaics.** The plots `results/vision/test_val_batch*.jpg`, produced by
  the training run, are gitignored and **never used in the report or slides**, because their
  stamps are not blurred.
- **No API calls.** Nothing is sent to an external service: no cloud LLM, no cloud API. The optional
  explanation writer uses a local Ollama server on the same machine. Everything runs locally, and
  the cost is 0 EUR per claim.
- **No secrets.** There are no secrets or personal data in the repository: no `kaggle.json`, no
  `.env`.

## 4. Transparency

- **Citations.** Every decision cites the evidence IDs (`ev-*`) and contract clauses (`C-0X`) it
  relies on. The validator rejects any citation that does not exist (0.0% invalid citations).
- **Citations support the conclusion.** A separate check confirms that the cited evidence
  supports the conclusion of the rule that fired (100% on all sets).
- **Blind arbiter.** The decision is made from the EvidenceStore alone, never from raw files.
  Tests check this, and so does the demo's "blind arbiter proof" button
  ([DEFENCE.md](DEFENCE.md#2-how-do-you-prevent-the-arbiter-from-using-a-raw-file)).
- **Explanations.** Every decision has a plain-language explanation that names the rule, the
  evidence and the clause, including the eligible-amount calculation.
- **Trace.** `trace.json` records every step, its status and timing, every error, and which image
  method was used (YOLO or SVG text).
- **Hallucination controls for the optional LLM writer** ([vericlaim/writer.py](../vericlaim/writer.py)):
  - it is off by default and never decides: it rewrites the final decision, and the canonical
    explanation stays the deterministic template;
  - it sees only the decision fields, the cited evidences and the cited clause texts, never a raw
    file or the claim form;
  - temperature 0 and a fixed seed;
  - every output is validated: only the decision's own citation IDs, the rule's required clauses
    present, every number and date found in its input, no accusatory wording ("fraudulent",
    "proven", "guilty", "frauduleux", "fraude avérée"), the letter marked DRAFT;
  - a rejected text is regenerated with the reasons at most twice, then the template is used, and
    `trace.json` records the attempts, the reasons and the outcome;
  - what it cannot catch: a non-numeric statement not supported by the evidence (e.g. a damage
    location). That is why its text is a draft for a human and is shown next to the template.
- **Drafts.** Every letter starts with "DRAFT generated automatically by VeriClaim. It must be
  reviewed before it is sent."
- **Limits are documented.** The SVG images of the synthetic claims are read as text, not by
  vision, and every result that depends on this says so ([README.md](../README.md#limits)).

## 5. Known biases

- **VehiDE photos may not match local claims.** The detector was fine-tuned on VehiDE, a set of
  Vietnamese street photos taken by insurance inspectors. Car models, colours, lighting, camera
  phones and framing may not match Moroccan or European claims. Accuracy on such photos is **not
  measured**.
- **Weak on subtle damage.** AP50 is 0.27–0.31 for cracks, dents and scratches, against 0.84 for
  broken glass, and about 1 damaged photo in 10 gets no detection (image-level recall 89.8%). A
  claimant with subtle damage is therefore more likely to be sent to human review for "no image
  shows damage". That costs time, but the claim is not refused.
- **False alarms unknown.** The rate of false alarms on undamaged cars is **not measured**: the
  VehiDE test set has no undamaged photos.
- **Languages.** Text rules cover French and English only. Claims in other languages would lose
  severity words and estimate fields, and would then go to human review.
- **Synthetic labels.** The rules and the test labels come from the same contract. The scores
  show the rules match the specification, not that the specification is fair to real claimants.

## 6. Fairness of outcomes

- **No protected attributes.** No decision rule uses age, gender, nationality, address, name or
  any other personal attribute. The inputs are incident facts (date, type, description,
  amounts), the policy (period, coverage, deductible), the estimate and the damage evidence
  ([vericlaim/facts.py](../vericlaim/facts.py)).
- **Same rules for every claim.** The same rules apply to every claim, and the same input gives
  the same decision.
- **Indirect bias is not tested.** Indirect bias, for example through the detector's photo
  quality or language coverage above, is **not measured**.

## 7. Accountability

- **A person sends every decision.** Every output is a draft: the letter is marked DRAFT and must
  be reviewed before it is sent. Even an `automatic` route produces a proposal for an insurance
  handler, not a real insurance decision.
- **Reviewers see everything behind a decision.** `decision.json`, `evidence-store.json`,
  `trace.json` and the letter are written for every claim, so a reviewer can see the evidence,
  the rule, the clause and the processing steps.
- **Rules are fixed and versioned.** The rules are in [vericlaim/arbiter.py](../vericlaim/arbiter.py),
  and every change is in Git history. The evaluation protocol forbids tuning on the independent
  test split ([eval-protocol.md](eval-protocol.md)).
