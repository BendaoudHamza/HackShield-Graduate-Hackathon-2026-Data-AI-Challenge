# Demo script (5–8 minutes)

Follows the demonstration format of [SUBMISSION.md](../SUBMISSION.md): incoming claim → specialists' outputs → EvidenceStore → decision, citations and fraud score → degraded case. Then the numbers and the limits. Target: **7 minutes**, 1 minute of margin.

The demo machine needs the YOLO weights in `models/vehide-yolov8-seg.pt` (see [models/README.md](../models/README.md)); the real photos are in `data/real-photos/`.

## Before the defense (10 minutes before)

```powershell
# terminal 1
conda activate vericlaim; cd backend
uvicorn vericlaim.api.main:app
# terminal 2
cd frontend; npm run dev
```

- Open http://localhost:5173: the header must show **API OK**. Note the LLM pill ("actif" or "mode déterministe") and say which mode the demo uses.
- **Pick the mode in advance.** The default for the demo is deterministic (`LLM_ENABLED=false` and `RAG_USE_DENSE=false` in `.env`): instant, free, identical to the reported numbers. Mention that the LLM arbiter exists and runs under the same validator. Do not demo with `RAG_USE_DENSE=true`: CLM-SYN-001 then goes to human review (see [limitations.md](limitations.md)).
- Run the 4 demo cases once so the "Dossiers" table is filled. The first analysis after startup loads the models (up to 30 s); the next ones take about 1 s. Rerunning during the demo is fine.
- **Warm up the image model** (the first photo takes about 9 s to load the model, then about 0.3 s): in "Nouveau dossier" submit `CLM-DEMO-PHOTO`, policy `POL-SYN-AUTO-001`, collision on 17/11/2026, files `data/real-photos/damaged-front-scrape-bw.jpg` + `data/sample-claim/repair-estimate.txt`. Expected: covered, automatic, 1 550 EUR, two `scratch` image evidences. Keep this claim open in a tab.
- Have ready for the degraded case: `data/real-photos/clean-blue-coupe.jpg` + `data/sample-claim/repair-estimate.txt`.
- Keep a browser tab open on `results/README.md` (backup numbers) and one on http://127.0.0.1:8000/docs.

## Timeline

| Time | Screen | What to show | What to say |
|---|---|---|---|
| 0:00–0:45 | (title) | the problem | AXA handlers read declarations, estimates, photos and the policy before deciding. VeriClaim prepares a decision proposal in which **every sentence cites a piece of evidence**, and sends anything uncertain to a human. |
| 0:45–1:30 | Dossiers | demo cases, KPIs | 10 agents in 5 roles: intake, documents and contract (RAG), image, fraud, arbitration. Each input is read by a specialist; only facts with an id reach the decision. |
| 1:30–3:00 | Detail CLM-DEMO-PHOTO, tabs **Agents** then **Preuves** | the specialists' outputs, then the EvidenceStore (filter `image`, `pdf`, `contract`) | Each agent has a status, a latency and the evidences it produced. A real photo: YOLOv8-seg finds two scratches, each a citable evidence. The EvidenceStore is the only thing the arbiter can read; it is validated against the official JSON schema. |
| 3:00–4:00 | Tab **Décision** | hover `ev-pdf-estimate-amount` and `ev-contract-c-05` | Covered, 1 550 EUR = estimate 1 850 − deductible 300. Hover: the fact behind each citation. C-01 and C-05 cited. Arbiter: rules (or LLM), guardrails applied: none. |
| 4:00–5:00 | Run CLM-SYN-003, tab **Fraude & cohérence** | gauge 0.73, 3 signals with their evidences | Declared amount 5.3× the estimate, estimate dated 7 days before the incident, vague wording. Score 0.73 ≥ 0.6 → fraud review. **A signal is not proof of fraud (C-04)**: a human decides. |
| 5:00–6:00 | **Nouveau dossier**: degraded case | submit a collision claim with the estimate and the photo of an **undamaged** car (`clean-blue-coupe.jpg`) | The photo shows no damage while a collision is declared → contradiction `no_visible_damage` → `human_review`. The system explains why it stops; nothing is invented. Second degraded case in one sentence: no estimate (CLM-SYN-002) → `human_review` citing `ev-form-missing-repair-estimate`. |
| 6:00–7:00 | **Évaluation** (blind run selected) | KPIs, confusion matrix, then switch to `document_down` | 40 hidden cases, seed never used in development, run once: 100 % decision and route, 92.5 % exact match. The blind run found a real bug (C-05 not cited for a 0 EUR deductible), fixed afterwards and reported as "not blind". Fault runs: an agent or the LLM down → accuracy drops **on purpose**, **0 unsafe payments**. |
| 7:00–7:30 | (closing) | limits | Synthetic data, rule-based fraud score not calibrated on real fraud, BM25 weak on French. Damage model: mask mAP50 0.42 on VehiDE, 8 / 11 real photos correct, 0 missed, 3 refused as low quality; dents are often missed, so image evidence supports but never decides. |

## Backup plans

| Problem | Fallback |
|---|---|
| LLM provider slow or down | switch to `LLM_ENABLED=false` and restart uvicorn (10 s); this is the mode of the reported numbers |
| Frontend does not start | use http://127.0.0.1:8000/docs: `POST /cases/CLM-SYN-001/run`, then `GET /claims/CLM-SYN-001/summary` |
| API does not start | `python -m vericlaim.orchestrator --no-llm --no-dense` prints the 4 decisions; show `results/example-decision.json` |
| No network (fonts / icons) | the UI still works; icons show their text names |

## Defense questions (SUBMISSION.md)

**Which part is deterministic and which is probabilistic?**
Deterministic: intake, classifier, form, consistency, fraud score, guardrails, citation validator, amount computation, and the rule-based arbiter. Probabilistic: the optional LLM steps (document reading, arbiter, letter wording), contract retrieval ranking, and the YOLO image detector. Every probabilistic output is checked by deterministic code before it counts.

**How do you stop the arbiter from using a raw file?**
The arbiter's prompt is built only from the EvidenceStore: ids, short facts, confidences. No file path, no raw text, no image. Tested: the prompt contains no path and no raw estimate text (`tests/test_agents_decision.py`).

**How do you detect an invented citation?**
The citation validator checks that every cited `evidence_id` exists in the store, that every clause is backed by its `ev-contract-*` evidence, and that the amount matches estimate − deductible. On failure the arbiter regenerates (at most 2 times), then the claim goes to human review with `citation_invalid`.

**Which cases must go to a human?**
Missing estimate or unknown policy, minor inconsistencies, no clause justifying coverage, low confidence, an agent that failed, or disagreement between the LLM and the rules → `human_review`. Major contradictions or high fraud risk → `fraud_review`. Guardrails are code, not prompts ([docs/error-states.md](error-states.md)).

**What did you measure, and what remains unmeasured?**
Measured: decision, route, risk, clauses, amount, exact match, fraud precision / recall, citation validity, unsafe payments, latency and cost, on reference, dev and hidden splits, plus 3 fault scenarios. Not measured: real claims, real fraud (the labels follow our business rules), French-language retrieval quality, the LLM mode at scale, and the image model inside the claim-level evaluation (the detector alone has mAP50 0.42 on VehiDE validation; the generated cases have no real photos).

## Words to avoid

- "Fraud detected" or "fraudster" → say "fraud signals, sent to fraud review".
- "100 % accurate" without context → say "100 % on our synthetic hidden split, 92.5 % exact match in the blind run".
- "The AI decides" → say "the system proposes, a handler validates".
