# VeriClaim: the demo script

A live demo of about 7 min 30. It follows the five steps of `SUBMISSION.md` ("Format de démonstration"), then
shows the letter to the customer. One customer sends a claim from the portal in French. The insurer's team reads
the same claim in the workspace. Every value quoted below was checked by `backend/scripts/demo.py rehearse` on
11 Dec 2026 (all checks passed).

| Time | Kit step | What the jury sees | Where |
|---|---|---|---|
| 0:00 | | The problem and our rule: a model never decides | Slide or portal home |
| 0:30 | 1. Incoming claim | A French customer declares a collision; a wrong photo is caught before sending; each file shows its upload bar | Portal |
| 1:50 | 2. Specialists | Damage boxes and parts on the photos, the estimate read by NuExtract3, the side read from the story, each agent's time | Workspace |
| 2:50 | 3. EvidenceStore | 31 records with their ids; the arbiter reads only them (test run live with `data/` hidden) | Workspace, terminal |
| 3:40 | 4. Decision | Covered, settled automatically, 2,384.83 EUR, 16 citations, fraud score 0; the letter sent at once; 'Track my claim' | Workspace, portal |
| 4:40 | 5. Degraded cases | A fraud check (0.88), a missing estimate (C-03), a refusal that a person must sign before it leaves | Workspace, portal |
| 6:40 | | What we measured, and the limits | Slide |
| 7:20 | | Close | |

To fit 5 minutes, cut in this order: the terminal test in step 3, the missing estimate in step 5, the fraud check
in step 5 (keep the signed refusal: it answers "which cases must go to a person").

## Before the demo

### Start the stack (30 minutes before)

Use a database of its own for the demo: `prepare` deletes every claim of the database the backend uses.

```bash
docker compose up -d postgres
ollama pull numind/nuextract3:q4_k_m && ollama pull qwen3-vl:8b-instruct   # once
cd backend
uv sync --inexact --extra rerank                                            # once: the speech model's transformers
VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_demo \
VERICLAIM_DOCUMENT_KEEP_ALIVE=1h VERICLAIM_SIDE_KEEP_ALIVE=1h VERICLAIM_CHECK_CONDITIONS=false \
  uv run uvicorn vericlaim.api:app --port 8000
cd ../frontend && npm run dev                                               # http://localhost:3000
```

The models must be in `models/` (`damage_best.pt`, `parts_segmentation.pt`). The two `KEEP_ALIVE` settings keep
NuExtract3 and Qwen3-VL loaded in Ollama for an hour instead of 5 minutes, so the live claim does not wait for a
model to load. `prepare` reads an estimate, so it also loads them.

`VERICLAIM_CHECK_CONDITIONS=false` keeps the clause search's optional LLM condition check off, as it is by default,
even when a local `backend/.env` turns it on. With it on (11 Dec), the check read the live claim's crack and dent
boxes as a mechanical failure and said exclusion C-02 applies, so the claim went to a person (rule 6) instead of
being paid. `rehearse` catches it: the live claim's checks fail.

### Rehearse (the day before), then prepare (5 minutes before)

```bash
cd backend
uv run python scripts/demo.py rehearse   # plays the whole demo through the API and checks every value below
uv run python scripts/demo.py prepare    # resets the demo data again: run it last
```

`prepare` loads and decides the 4 sample claims and sends one French claim, a breakdown, that the rules refuse. It
prints that claim's reference (`CLM-WEB-…`): write it down for step 5. Run `prepare` after `rehearse`. Otherwise the
live claim's photos are already in the database, and on stage they count as reused, a fraud signal.

### Open these tabs

1. Portal home, in French (switch the language in the header): http://localhost:3000
2. Workspace as **Claims handler** (Claire Martin): http://localhost:3000/admin
3. 'Track my claim' (Suivre ma déclaration), for the refusal claim: http://localhost:3000/track
4. A terminal in `backend/`
5. Optional: Langfuse, to show the claim's trace

### What to type and add (step 1)

| Screen | Value |
|---|---|
| Contract and incident | Policy `POL-SYN-AUTO-001`, date `30/10/2026`, place `Lille, parking du centre commercial`, event **Accident**, email `camille.demo@example.com` |
| What happened | `En reculant sur un parking, j'ai heurté un poteau avec l'arrière gauche de ma voiture.` |
| Photo 1, damage close-up | First `data/car-damage-photos/F_Normal_FN_1.jpg` (a car with no damage: the portal asks for another), then `R_Breakage_RB_154.jpg` |
| Photo 2, whole car | `data/car-damage-photos/R_Crushed_RC_240.jpg` |
| Photo 3, number plate | `data/car-damage-photos/R_Crushed_RC_182.jpg` |
| Documents | `data/test-documents/generated/fr-estimate-pdf__devis-garage.pdf`; the amount fills in by itself: 2,684.83 |

Put these files in one folder on the desktop beforehand, so the file picker opens on them.

## The script

### 0:00 Opening (30 s)

**Say.** "When a car claim arrives, an insurer reads photos, an estimate and a story, then applies a contract.
VeriClaim does the reading with AI models, but no model decides. The decision is 7 fixed rules applied to recorded
facts, and every decision cites its facts and the contract's clauses. Anything uncertain, suspicious or negative
goes to a person."

### 0:30 Step 1: the incoming claim (1 min 20)

**Do.** On the portal, click **Déclarer un sinistre**. Fill the first screen with the values above.

**Show.** Once the policy number and the date are typed, the portal checks the contract: "Contrat trouvé. En
vigueur le 30 oct. 2026. Votre franchise est de 300 €." The **Panne** card is marked **Non couvert**.

**Do.** Write the story. On the photos screen, add `F_Normal_FN_1.jpg` as the damage close-up.

**Show.** The upload bar: "Envoi…", then "Envoyé. Vérification…", then **"Envoyé, mais à corriger"**: "Nous ne
voyons pas de dommage sur cette photo." Our damage model looked at the photo before anything was sent.

**Do.** Replace it with `R_Breakage_RB_154.jpg` ("Envoyé et vérifié"), then add the whole car and the plate. On
the documents screen, add the estimate: it is read as it is added, and the amount fills in (2 684,83). Review,
then **Envoyer ma déclaration**.

**Say.** "Each file is checked as it is added, so the customer fixes a problem now, not two weeks later. Nothing is
sent until the claim would pass our first checks."

**Show.** The sent screen: the reference (`CLM-WEB-…`) and the list of files received. The analysis starts now and
takes about 25 seconds (the estimate's reading is most of it).

### 1:50 Step 2: the specialists (1 min)

**Do.** In the workspace, open **Claims**. The new claim is at the top; open it. Go to **Photos and documents**.

**Show.**
- **Photos**: each damage box from our fine-tuned YOLO model (`car-damage-yolo11m-ft`), with the parts it touches
  from the parts model. The whole-car photo shows a broken rear left lamp (0.82) and a scratched rear bumper (0.83).
  Do not dwell on the close-up: seen this close, the parts model names the bumper "front-bumper". If asked, that is
  a known limit, and the damaged side comes from the story and the estimate instead.
- **Documents**: the estimate read by NuExtract3 (local, on Ollama). It shows reference DEV-4517, Peugeot 208,
  PP-171-HC, damage at the rear left, 2,684.83 EUR including 447.47 VAT. **Second check**: "Same total and date",
  from a rules reader that reads the same document.
- **History**, **Processing history**: one line per agent with its time. The form agent took 0.02 s, images
  1.3 s, the estimate 18 s, the side reader (Qwen3-VL 8B, which reads "rear left" in the story) 2.8 s, and the
  clause search under 0.01 s.

**Say.** "Five specialists, each reads only its own files and writes facts. The coordinator that runs them is plain
code: it decides the steps, and a failing agent becomes an error record, never a guess."

### 2:50 Step 3: the EvidenceStore (50 s)

**Do.** Still in **Photos and documents**, scroll to **Every fact found (31)**: a radar of how sure each fact is,
with the list below it.

**Show.** The ids: `ev-form-incident-date`, `ev-policy-dates`, `ev-policy-deductible`, `ev-image-whole-car-broken-lamp-1`,
`ev-pdf-estimate-amount`, and `ev-contract-dates-c-01` (a clause found by the clause search). Each record carries
its source, its confidence and the file it came from.

**Do.** In the terminal:

```bash
uv run pytest tests/test_arbiter_blind.py tests/test_citations.py -q     # about 2 seconds
```

**Say.** "This test makes every file under `data/` impossible to open, then decides the four sample claims again.
The decisions are the same, and no file was even tried: the arbiter reads only the EvidenceStore. The other tests
give the arbiter an invented id and a clause from another contract version: the claim goes to a person."

### 3:40 Step 4: decision, citations, fraud score (1 min)

**Do.** Go back to **Summary**.

**Show.**
- **Settled automatically**, covered, rule 7. The amount the contract allows: the lower of 2,684.83 claimed and
  2,684.83 on the estimate, minus the 300 EUR deductible, gives **2,384.83 EUR** (clause C-05).
- **Contract clauses** C-01 and C-05, with their text (general conditions v1). **Full explanation** gives the
  dates, the damage, the two amounts and the deductible. Behind it, the decision cites 16 ids (14 records and the
  2 clauses), and each one was checked to exist before the decision was saved.
- **Fraud score 0**, below the 0.5 threshold. The five signals of the plan were checked, and none fired.
- **Letter to the customer**: **Sent automatically**, in French, because the customer wrote in French. It opens with the
  decision: "Nous acceptons votre sinistre … et vous verserons 2 384,83 €". Then come what we checked, the
  calculation line by line, clauses C-01 and C-05 word for word with the contract version, and "Vous pouvez
  demander qu'une personne réexamine votre dossier".

**Do.** Open the letter's link, or 'Track my claim' with the reference and `camille.demo@example.com`.

**Show.** The timeline ends at **Décision**, with **Notre courrier** below it. The customer never sees a fraud score.

**Say.** "The letter is written only from the facts the decision cited, never from a model's free text. An
acceptance within the rules is the only thing the system sends alone."

### 4:40 Step 5: degraded cases (2 min)

**1. A fraud pattern (30 s).** Open **CLM-SYN-003** (a sample claim from the kit).

**Show.** **Fraud check**, score **0.88**, with three signals, each with its weight and the records it rests on:
- the estimate is dated 18 Nov, before the declared incident on 25 Nov (0.6);
- 9,800 EUR claimed, more than twice the 1,850 EUR estimate (0.5);
- two files already sent with CLM-SYN-001 (0.4).

The score is 1 − (0.4 × 0.5 × 0.6) = 0.88. Nothing is paid or refused: the fraud analyst looks first (clause C-04).

**2. A missing estimate (30 s).** Open **CLM-SYN-002**.

**Show.** **Needs a handler**, rule 4, with the tag **Missing documents** and the task "Repair estimate missing".
The panel shows **Fraud risk: Unknown**, not low and not high: "Not weighed: the evidence is incomplete, and missing
evidence is not a sign of fraud." Clause C-03 says the same: "Missing evidence does not prove fraud; it requires
human review." The claim is never refused for a missing file.

**3. A refusal a person must sign (1 min).** Open the breakdown claim that `prepare` sent (the `CLM-WEB-…` reference
you wrote down).

**Show.** The rules decided it: a mechanical failure without a collision is excluded (rule 3, clause C-02). But
the **Letter to the customer** is a **Draft, not sent**. In the 'Track my claim' tab, open that reference with
`camille.demo@example.com`: the customer sees **En cours d'examen**, "Certains points demandent l'avis d'une
personne", not a refusal, and no letter yet.

**Do.** Back in the workspace, as Claire Martin, read the draft and click **Sign and send**. Reload 'Track my
claim'.

**Show.** The timeline now ends at **Décision**, and **Notre courrier** gives the refusal. It says why ("votre
contrat ne couvre pas une panne mécanique sans collision") and quotes clause C-02. Then come what to do: reply or
write to the complaints address with an answer within 2 months, then La Médiation de l'Assurance (free), and the
2-year limit of article L114-1. It is signed "Claire Martin, gestionnaire sinistres".

**Say.** "A machine may accept a claim, but it never refuses one alone: a refusal leaves only once a claims handler
has read and signed it (GDPR article 22). A fraud analyst cannot sign it, nor can the admin."

### 6:40 What we measured (40 s)

**Say.** On the 82 dev claims (generated with fixed seeds, labelled by hand from the plan), with the real models:
- 81 are fully right (decision, route, fraud risk, clauses, amount), with **0 wrong automatic payments**;
- fraud flags have precision and recall 1.0 (18 of 18);
- 100 % of cited ids exist, and 98.5 % of clauses rest on a record;
- 49 % of claims go to a person;
- each claim takes 17 s on average (36 s at p95) on a laptop, with every model local, so no API cost.

The one miss is a mild hood dent the damage model does not see, and that claim goes to a person.

Limits to say plainly:
- the labels are synthetic, so this shows the contract is applied consistently and resists bad files and
  injections, not how much real fraud we catch;
- the damage model knows 6 kinds of damage;
- real photos do not give the damaged side yet;
- the general conditions are in English, so a French letter quotes them in English ("texte original").

### 7:20 Close (10 s)

**Say.** "Every decision cites facts you can open, every doubt goes to a person, and the customer gets a letter
they can understand and contest."

## If something goes wrong

| What happens | What to do |
|---|---|
| The live claim is not decided after 60 s | Keep talking through step 2 on **CLM-SYN-001**: the same path (covered, rule 7, 1,550 EUR, letter sent by the system). Come back to the live claim at step 4 |
| Ollama is down or slow | The estimate's reading fails, becomes an error record, and the claim goes to a person: show it as a degraded case. It never pays on a failed reading |
| The wrong photo is accepted | Say the check is a model with a threshold, and carry on; the claim still needs the damage photo to pay |
| The portal will not send | Open **CLM-SYN-001**, the kit's sample claim: it went the same way (covered, rule 7, 1,550 EUR, letter sent by the system) |
| A claim shows "reused" files | `prepare` was not run after `rehearse`. Run it again: it takes about a minute |
| The live claim goes to **Fraud check** with "Estimate before incident" | The date was entered wrong: it must be 30/10/2026 (the portal writes it in words under the field). Show it as a degraded case: the system caught a date that does not fit the estimate |
| The live claim goes to a person: "the condition check found that the exclusion C-02 applies" | The backend runs with the optional condition check on (a local `backend/.env`). Restart it with `VERICLAIM_CHECK_CONDITIONS=false` |

## The jury's questions (SUBMISSION.md)

**Which part is deterministic, which is probabilistic?** Probabilistic parts only read: the damage and parts models
(YOLO), the document reader (NuExtract3, checked by a rules reader), the side reader (Qwen3-VL 8B, with a regex
when it fails) and the clause search's ranking. Each writes a record with a confidence. Everything that decides is
code: the coordinator, the first checks, the fraud score (5 signals with fixed weights), the consistency audit,
the 7 rules, the citation check, who reviews in which order, and the letter's template.

**How do you stop the arbiter from using a raw file?** The arbiter takes only the EvidenceStore. The test
`tests/test_arbiter_blind.py` makes every file under `data/` impossible to open and decides the claims again: same
decisions, no file tried (shown live in step 3).

**How do you catch an invented citation?** Before a decision is saved, every cited id must be a record of its
EvidenceStore or a clause of the policy's contract version (`citations.py`). Otherwise the claim goes to a person
(`citation_invalid`) and the unknown ids are dropped (`tests/test_citations.py`). The letter quotes only cited
records, and clause texts taken from the database at the decision's contract version.

**Which cases must go to a person?**
- missing or unusable evidence (rule 4, C-03), never refused;
- a fraud score of 0.5 or more, or a contradiction (rule 5): the fraud analyst first;
- a story its two readers read two ways, hidden text in a document, an estimate without a total including tax, or
  an amount above 10,000 EUR (rule 6, decision D7);
- an invalid citation;
- every refusal, before its letter leaves.

**What did you measure, and what errors are not measured?** Measured: the dev set above, and an end-to-end run
through the portal with real photos and documents (the 4 sample claims and 13 portal claims, with the people's
reviews played; 292 checks, letters included). Not measured: real fraud (synthetic labels), the holdout set (run once, for the reported numbers), the
damaged side on real photos, and whether customers understand the letter.
