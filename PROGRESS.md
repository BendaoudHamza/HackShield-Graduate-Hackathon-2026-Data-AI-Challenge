# VeriClaim: progress

Where team Makers stands on the evening of 11 Dec 2026, on the `makers` branch (on the team fork). The
plan is `docs/IMPLEMENTATION_PLAN.md`; each part has its spec in `specs/`.

## The pipeline

```
claim + files -> 1 intake -> 2 agents (form, documents, images, voice, side reader) -> EvidenceStore
              -> 3 fraud score + consistency audit + clause search -> 4 blind arbiter (7 rules) -> 5 citation check
              -> decision -> a person settles it if needed -> stage on 'Track my claim' -> letter
```

| Step | What it does | Status |
|---|---|---|
| Customer portal | Home page; 5-step claim form in English and French; guided photos (each photo must show what its slot asks for: a whole car, damage, a readable plate); each file checked as it is added, with a bar for its upload and its check (sent, checking, fine, to fix, failed) and a bar for the whole claim being sent; a review step; nothing is sent until step 1 would accept it (amount up to 10,000,000 EUR, date not in the future, known policy, readable files); 'Track my claim' | Built |
| 1 Intake | Checks the claim (schema, dates, policy) and every file (type, darkness, size, password, content); lists missing documents; a confirmation email per claim (kept in an outbox until a mail server is set) | Built (spec 001) |
| 2a Form agent | The claim's facts, its files, missing documents and policy as records (`ev-form-*`, `ev-missing-*`, `ev-policy-*`); a file already sent with an earlier claim | Built |
| 2b Document agent | Estimates, invoices and accident reports (PDF, scan, phone photo, text) read by NuExtract3 on Ollama and checked by a rules reader; hidden text left out and named | Built |
| 2c Image agent | Damage (`car-damage-yolo11m-ft`, read flipped and resized too), every part a damage box touches with its side (`car-parts-segmentation-m`), reused photos (pHash); the sample SVG drawings | Built |
| 2d Side reader | The damaged side from the customer's description, by Qwen3-VL 8B (regex when the model fails) | Built |
| 3 Fraud score | The plan's 5 signals and weights, score = 1 - prod(1 - w) | Built |
| 3 Consistency audit | Dates, plates, damaged side, place of the accident; a description its two readers read two ways is "ambiguous" and goes to a person | Built |
| 3 Clause search (RAG) | The general conditions' clauses behind each decision, as `ev-contract-*` records the decision cites; never decides | Built (spec 005) |
| 4 Blind arbiter | The plan's 7 rules, first match wins, from the EvidenceStore only | Built (spec 003) |
| 5 Citation check | Every cited record and clause exists | Built |
| Reviews | The fraud analyst clears or confirms a suspicion first; then a claims handler confirms or overrides, paying at most the claimed amount; each review is signed by the signed-in person | Built |
| Claim stage | Received -> Being reviewed -> Expert assigned -> Decision. A claims handler moves it in the workspace (and names the expert); the customer sees it on 'Track my claim', never the fraud score or a suspicion | Built |
| Insurer workspace | Role chooser (roles checked by the server), queues by route, attention flags on weak evidence, the decision panel, the review panel, the stage card, photos with damage boxes and parts, documents, records, runs, policies, general conditions with the clause text, operations, claim delete | Built (specs 002, 003) |
| Traces | Langfuse, one trace per claim: each step with what it read and wrote, and every question of the clause search. Off unless its keys are set | Built |
| Letter | Written in the customer's language from the decision's records and the clause text, the decision first, then what we checked, the amount, the clauses, who decided, how to ask for a person, complain or go to the mediator (refusals: the 2-year limit). An automatic acceptance is sent at once; a refusal or a person's decision waits as a DRAFT until a claims handler signs it; never a fraud word. Sent through the email outbox and shown on 'Track my claim'; a refusal shows there only once signed | Built |
| 2e Audio agent | The voice statement (recorded in the portal, sent as 16 kHz WAV) transcribed by Qwen3-ASR-0.6B; its facts (date, place, kind of incident, damage, other vehicle, injuries, police) read by NuExtract3 as `ev-audio-*` records, kept only when the statement says them; the spoken date, kind of incident and side checked against the form and documents | Built (d9842cb) |

## Measured

`data/mock-dataset` holds two sets of 82 claims, generated with fixed seeds beside the given dataset (left
untouched). Each claim changes one fact of a clean claim, or tests the edge of a rule, a document format, a prompt
injection, a real photo, a contradiction, or a story told in other words. The labels are written by hand from the
plan; the generator imports nothing from the decision code.

Dev set, real models (NuExtract3, both YOLO models, Qwen3-VL 8B), today fixed to 2026-12-10, on the code of
11 Dec evening:

| Measure | Value |
|---|---|
| Correct (decision, route, fraud risk, clauses, amount) | **81 / 82** |
| Wrong automatic payments | **0** (automatic route precision 1.0) |
| Fraud flag precision / recall | 1.0 / 1.0 (18 of 18) |
| Cited ids that exist; clauses backed by a record | 100 %; 98.5 % |
| Claims that go to a person | 49 % |
| Time per claim (mean / p95), varies with the machine's load | 17 s / 36 s |

The one claim still wrong is a real photo whose mild hood dent the damage model misses (it goes to a person).

End to end through the portal, with real car photos and real-format documents: the 4 sample claims and 12 portal
claims (covered, two fraud patterns, missing estimate, excluded type, before the policy, hidden text, visible
injection, phone-photo estimate, scanned estimate, missing estimate with review signals, small photo), each with
its people's reviews played through the API. Every check passes (one case's test data was fixed and the claim sent
again), and every step shows in the claim's trace. Run again on 11 Dec at night with the letters, and a photo sent
later to a claim that had none: 292 of 292 checks pass. `backend/scripts/demo.py rehearse` plays the demo of
`DEMO.md` the same way and checks every value it quotes.

The holdout set is run once, for the numbers we report: not yet.

## Decisions taken on 11 Dec (spec 003)

- A description its side reader and its own words read as opposite sides goes to a person (rule 6), instead of
  raising a doubtful fraud signal.
- A photo step 1 finds too small still counts when the image agent finds damage on it (spec 001 only flags it).
- D6: missing evidence with review signals (score >= 0.5 or a contradiction) goes to the fraud analyst first.
- D7: an estimate without a total with tax, or a claimed amount or an estimate above 10,000 EUR, goes to a person.
- D8: an override pays at most the claimed amount.
- D9 (the letter): the confirmation email's plain template, not Jinja2. An automatic acceptance is sent by the
  system; a refusal, and any decision a person settled, is signed by a claims handler first. 'Track my claim' shows a
  refusal only once its letter is signed. The insurer's name, complaints address and mediator are settings.
- A photo is needed to pay, never to refuse: a claim without one goes to a person (rule 4, C-03), and a photo sent
  later counts only once it is usable.

## Known limits

- The damage model knows 6 types (dent, scratch, crack, shattered glass, broken lamp, flat tyre). A crushed front
  has no type of its own, and mild dents on glossy paint are missed. A missed damage sends the claim to a person;
  it never pays.
- Real photos give no damaged side to the checks yet (the parts model sometimes swaps left and right); the
  description, drawings and documents do.
- A neighbouring town is seen as another place: the claim goes to a review, never to a refusal.
- The labels are synthetic: the numbers show the contract is applied consistently and resists bad files and
  injections, not how well real fraud is caught.

## Next

1. Check the draft list of damaged parts (`data/car-damage-photos/damaged-parts.json`), then measure again.
2. Run the holdout set once.
3. Spec 003 leftovers: verify.md; ruff is not clean yet (`intake.py`, `api.py`, `load_data.py`).
4. Explanations written by an LLM from the cited records.
5. Slides and `SUBMISSION.md`; rehearse `DEMO.md` (the demo script).

## Run it

```bash
docker compose up -d postgres                  # Postgres 16
cd backend && uv sync
uv run pytest                                  # the tests (skipped parts: Ollama or Postgres not running)
uv run python -m vericlaim run                 # the four sample claims, end to end
uv run python -m vericlaim mock                # regenerate the mock dataset (same bytes)
VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_eval \
  uv run python -m vericlaim eval ../data/mock-dataset/dev
cd ../frontend && npm run dev                  # the portal and the workspace, on http://localhost:3000
```
