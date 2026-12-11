# Demo script and jury answers (7 minutes)

## Before the demo

```bash
pip install -e ".[dev,ocr,demo]"
python scripts/download_vision_model.py      # optional, real photos (~55 MB)
vericlaim eval                              # regenerates results/ and metrics
```

Everything below works **without** an LLM key and without the vision model: the
deterministic fallback and the synthetic vector drawings are the primary demo path.

## 0:00–0:45 — The dossier

Open `data/sample-claim`: `claim.json` (form), three damage drawings (SVG), one repair
estimate. Open `data/sample-voice-claim` for the audio variant: the same claim plus a
synthetic French voice statement. Say: *"Everything is synthetic; no personal data."*

## 0:45–2:00 — Run the pipeline

```bash
vericlaim run data/sample-claim --out /tmp/decision.json
```

Show the JSON: decision `covered`, route `automatic`, eligible amount 1550 EUR,
fraud score 0.05, citations including `C-01` and `C-05`.

## 2:00–3:00 — Evidence, not prose

Open the evidence store produced by the same run (the JSON shows the decision; the
portal shows the store). Point at `evidence_id` values (`ev-form-incident-date`,
`ev-pdf-estimate-amount`, `ev-image-side-front-left-door`) and their `source_ref`.
Say: *"Every sentence in the decision must reference one of these identifiers."*

## 3:00–4:00 — Consistency and fraud

Run the fraud case:

```bash
vericlaim run data/synthetic-dataset/claims.json   # or the portal CLM-SYN-003
```

Route `fraud_review`, score 0.6439, signals: amount mismatch, severity contradiction,
unverifiable circumstances. Say: *"A score is a review prior, never proof."*

## 4:00–5:00 — Decision and citations

Show `C-04` and the explanation: contradictions, no automatic accusation, route to a
human. Then show `CLM-SYN-002`: missing estimate → `human_review`, cited `C-03`.
Say: *"Missing evidence is not fraud; it is a review."*

## 5:00–6:00 — Multimodal and degraded cases

Run the voice claim (Whisper `base`, CPU):

```bash
vericlaim run data/sample-voice-claim --out /tmp/voice-decision.json
```

Show the audio evidence (`ev-audio-transcript`, date/amount/zone) and the covered
decision. Then open the portal:

```bash
vericlaim demo
```

In the portal, pick `CLM-SYN-001` with perturbation `missing_estimate`, then
`amount_tampered`. Show: human review vs fraud review, and the scan perturbation if OCR
is installed (`scanned_estimate`). Say: *"The graph always reaches a serializable
outcome, even when a file is unreadable or the model is down."*

## 6:00–7:00 — Limits and close

Close on: blind arbiter (raw files deleted test), three-level citation validation, 184
tests, held-out VehiDE validation 30/30 with the fine-tuned two-class model, and the
known limits (no audio, no multi-page scanned PDFs, two-class photo model, small fraud
pack).

## Five jury questions

**1. What is deterministic, what is probabilistic?**
Deterministic: orchestration, validation, rule table, fraud weights, routing,
eligibility. Probabilistic: optional extraction confidence, optional dense reranking,
LLM narrative (validated). The LLM never chooses the control flow.

**2. How do you know the arbiter does not read raw files?**
The arbiter receives a serialized brief containing only the evidence store, clauses and
computed summaries. A test deletes every raw attachment and re-runs the decision: the
outcome is identical.

**3. How do you catch an invented citation?**
Three-level validator: the identifier must exist, be referenced by the decision text,
and clause identifiers must exist in the parsed contract. Failures are rejected and
regenerated; the committed runs contain zero invalid citations.

**4. Which cases must go to a human?**
Missing required evidence (C-03), material contradictions (C-04), high fraud score,
invalid or unreadable input, and any failed extraction.

**5. What did you measure, and what remains unmeasured?**
Measured: 4/4 official cases, 7 perturbation behaviours, 184 tests, citation existence,
fraud P/R/F1, extraction accuracy, latency, VehiDE validation detection. Unmeasured:
real claim accuracy, true fraud rate, multi-page scans, audio, and the generalisation of
the fraud weights.

## Fallbacks

- No LLM key: `decision_basis` is `deterministic_fallback`; explain that the narrator is
  optional and the decision is unchanged.
- No vision extra or weights: real-photo assessment is skipped; the synthetic vector
  path demonstrates the image modality.
- No OCR extra: scanned estimates route to human review; no crash.
