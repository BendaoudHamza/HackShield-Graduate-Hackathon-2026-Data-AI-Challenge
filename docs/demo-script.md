# Demo script and jury answers (7 minutes)

## Before the demo

```bash
pip install -e ".[dev,ocr,audio,demo]"
vericlaim eval                              # optional: regenerates results/
vericlaim demo                              # portal: http://localhost:8501
```

Everything below works **without** an LLM key and without vision weights: the
deterministic fallback and the synthetic vector drawings are the primary path.

## 0:00–0:45 — The dossier

Open `data/sample-claim`: `claim.json` (form), three damage drawings (SVG), one repair
estimate. Mention `data/sample-voice-claim` for the audio variant. Say: *"Everything is
synthetic; no personal data."*

## 0:45–2:00 — Run the pipeline

In the portal, mode **Démonstration**, pick the demonstration claim and click
**Analyser le dossier**. Show the header: `covered / automatic`, 1,550 EUR (1,850 minus
the 300 deductible), fraud 0.05, confidence 0.90, citations. Point at the four download
buttons: decision JSON, letter, evidence CSV, complete audit ZIP.

## 2:00–3:00 — Evidence, not prose

Open **Preuves**. Point at `ev-form-incident-date`, `ev-pdf-estimate-amount`,
`ev-image-side-front-left-door` and their confidence. Say: *"Every sentence in the
decision must reference one of these identifiers; the arbiter never sees the raw
files."*

## 3:00–4:00 — Consistency and fraud

Pick `CLM-SYN-003` in **Démonstration**. Show `fraud_review`, score 0.64, and the
**Fraude** tab: amount mismatch 0.81, severity contradiction 0.80, unverifiable
circumstances 1.0. Say: *"A score is a review prior, never proof; no automatic
accusation."*

Then show `CLM-SYN-002`: missing estimate → `human_review`, cited `C-03`. Say:
*"Missing evidence is not fraud; it is a review."*

## 4:00–5:00 — Decision and citations

Show `CLM-SYN-004`: mechanical failure outside the guarantees → `not_covered`, with the
exclusion clause `C-02`. Then open **Cohérence** on `CLM-SYN-001` with perturbation
`amount_tampered`: declared 9,800 vs estimate 1,850 EUR (81 %) → `fraud_review`. Say:
*"The contradiction is measured, shown and routed; the engine never invents intent."*

## 5:00–6:00 — Multimodal, upload and degraded cases

Run the voice claim from **Démonstration**: show `ev-audio-transcript` (Whisper `base`,
CPU) and the covered decision. Then switch to **Déposer un dossier**:

1. download the sample ZIP (button in the page);
2. upload it and click **Analyser le dépôt**;
3. show the same decision view and the download buttons.

Optionally show the batch sample ZIP (two dossiers) and the results table, then
**Évaluation** for the committed metrics. Say: *"The same engine accepts a folder, a
file upload or a ZIP batch; every run reaches a serializable outcome, even when a file is
unreadable or the model is down."*

## 6:00–7:00 — Limits and close

Close on: blind arbiter (raw-files-deleted test), three-level citation validation,
**229 tests**, 4/4 official cases, 9/9 perturbations, 40/40 held-out claims, 0 unsafe
payments, and the known limits (French TTS audio, no speaker verification, no zone
localisation on photos, no clean-photo false-positive measurement, no authentication,
small fraud pack).

## Five jury questions

**1. What is deterministic, what is probabilistic?**
Deterministic: orchestration, validation, rule table, fraud weights, routing,
eligibility, citation validation, letter template. Probabilistic: extraction
confidence, OCR/ASR, optional dense reranking, and the optional LLM narrative
(validated). The LLM never chooses the control flow.

**2. How do you know the arbiter does not read raw files?**
The arbiter receives only the serialized evidence store, clauses and computed summaries.
A test deletes every raw attachment and re-runs the decision; the outcome is identical
(`tests/test_arbiter_blind.py`).

**3. How do you catch an invented citation?**
The validator checks that the identifier exists in the evidence store, that the clause
exists in the parsed contract, and that the text supports the cited evidence. Failures
are rejected and regenerated; the committed runs contain zero invalid citations.

**4. Which cases must go to a human?**
Missing required evidence (C-03), material contradictions (C-04), high fraud score,
invalid or unreadable input, failed extraction, out-of-domain or out-of-policy claims.

**5. What did you measure, and what remains unmeasured?**
Measured: 4/4 official cases, 9/9 perturbations, 40/40 held-out claims, 229 tests,
citation existence, fraud P/R/F1 on the small pack, extraction accuracy, latency, OCR,
ASR and 400 VehiDE validation images. Unmeasured: clean-photo false positives, real
customer audio, true fraud rates in production, multi-tenant load and authentication.

## Fallbacks

- No LLM key: `decision_basis` is `deterministic_fallback`; the decision is unchanged.
- No vision extra or weights: real-photo assessment is skipped; the synthetic vector
  path still demonstrates the image modality.
- No OCR extra: scanned estimates route to human review; no crash.
- No audio extra: the voice claim reports a typed extraction issue; the rest of the
  dossier still produces a decision.
- Upload problem: use the **Démonstration** mode, which reads the shipped folders
  directly and needs no file picker.
