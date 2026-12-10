**Deliverables:**

- Rapport technique (PDF, FR): [docs/VeriClaim_Rapport_ExitCode.pdf](docs/VeriClaim_Rapport_ExitCode.pdf)
- Online demo, no installation needed: https://vericlaim.happyriver-905cb280.spaincentral.azurecontainerapps.io/

[results/metrics.md](results/metrics.md) (evaluation) ·
[results/example-decision.json](results/example-decision.json) (a decision with its citations) ·
[SUBMISSION.md](SUBMISSION.md) (checklist, each item mapped to its evidence) ·
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (hosting). **Quick start:** `pip install -r requirements.txt`
in a Python 3.11 venv, then `python -m vericlaim serve` (web app on http://127.0.0.1:8000).

<p><img src="web/src/assets/brand/vericlaim-logo-blue.png" alt="VeriClaim" height="64"></p>

# VeriClaim: explainable car-insurance claim decisions

VeriClaim takes a car-insurance claim (form, repair estimate, photos, policy) and returns a draft
decision: covered, not covered or undetermined. It also picks a route (automatic, human review or
fraud review), gives a fraud-risk score with named indicators, and writes a draft letter. Five
specialist agents (form, document, image, policy, audio), run in parallel after intake, write their
findings into a schema-validated **EvidenceStore**. A **blind arbiter** decides from that store
only, using fixed rules R1 to R7 that cite contract clauses. A **citation validator** rejects any
decision that cites evidence or a clause that does not exist. Everything runs locally on CPU, with no
external API and no LLM in the decision path. Two learned components feed evidence: a YOLO11s damage
detector fine-tuned on VehiDE (photos) and faster-whisper speech-to-text (an optional voice
statement). An optional local LLM (Qwen2.5 3B) can rewrite the final decision in plain language,
behind the citation validator; it is off by default and never changes the decision. The main demo
is a local web app (client, claims handler and technical audit spaces, FR/EN, phone-ready); it can
also be deployed to Azure Container Apps ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).

- **Team:** Exit code
- **Branch:** `BRANCH_Exit-Code` on [Totito3GG/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge](https://github.com/Totito3GG/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge)
- **Team members:** Mustapha Hamdaoui Alaoui and Yassir Drissi
- **Organizers' original README:** on the [`main` branch](https://github.com/Totito3GG/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/blob/main/README.md)
- **Defence Q&A:** [docs/DEFENCE.md](docs/DEFENCE.md) · **Responsible AI:** [docs/ETHICS.md](docs/ETHICS.md) · **Submission checklist:** [SUBMISSION.md](SUBMISSION.md)

## Quick start

Requires **Python 3.11** (tested with 3.11.9). Check `python --version` first: if your default
`python` is another version, create the venv with the 3.11 interpreter instead (Windows:
`py -3.11 -m venv .venv`, or `python3.11 -m venv .venv` with the Microsoft Store Python, which has
no `py` launcher; macOS/Linux: `python3.11 -m venv .venv`). Everything below runs from a
fresh clone, without VehiDE. VehiDE is only needed to retrain the detector and to run the three
photo claims (`PHO-*`). The install downloads about 1.4 GB (CPU PyTorch included) and took 4.5
minutes on our test machine.

**Windows (PowerShell)**

```powershell
git clone -b BRANCH_Exit-Code https://github.com/Totito3GG/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

.\.venv\Scripts\python.exe -m vericlaim serve                                    # web app, http://127.0.0.1:8000
.\.venv\Scripts\python.exe -m vericlaim run-all                                  # the 4 synthetic cases
.\.venv\Scripts\python.exe -m vericlaim run --claim data/sample-claim/claim.json # one claim
.\.venv\Scripts\python.exe -m pytest                                             # tests
.\.venv\Scripts\python.exe -m vericlaim evaluate                                 # writes results/metrics.md
```

**macOS / Linux**

```bash
git clone -b BRANCH_Exit-Code https://github.com/Totito3GG/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

.venv/bin/python -m vericlaim serve
.venv/bin/python -m vericlaim run-all
.venv/bin/python -m vericlaim run --claim data/sample-claim/claim.json
.venv/bin/python -m pytest
.venv/bin/python -m vericlaim evaluate
```

Notes:

- **Use the venv's Python.** A plain `python …` or `uvicorn …` may use another Python and fail with
  `No module named 'rank_bm25'`. More commands are in [docs/run.md](docs/run.md).
- **The web app needs no Node.js.** The built front-end is committed in `web/dist`; `serve` starts
  the API and the app on 127.0.0.1 only and opens the browser (`--no-browser`, `--port` to change).
- **The app listens on localhost only and sends no usage statistics:** it makes no request outside
  the machine, except FastAPI's optional `/api/docs` page, which loads Swagger UI from a CDN when
  opened.
- **Re-running changes some committed files.** `run-all` and `evaluate` rewrite `results/`; only
  timestamps and latencies change.
- **Some tests skip on a clean machine.** Six need the VehiDE photo files and one needs the voice
  extra and its model (`pytest -rs` lists them); all other tests pass (590 with both present).
- **Without VehiDE, "Ajouter la photo de démo" shows a notice** ("Photo de démo indisponible"): add
  your own JPG/PNG or go on without a photo; the claim is still sent and checked.
- **CPU-only torch is enough.** The detector runs on CPU unless `VERICLAIM_DEVICE` is set. A GPU is
  only needed for training: [docs/install-gpu.md](docs/install-gpu.md).
- **One claim from a format-B dataset:**
  `python -m vericlaim run --dataset data/synthetic-dataset/claims.json --claim-id CLM-SYN-003`.
- **Outputs** go to `results/<claim_id>/`: `decision.json`, `evidence-store.json`, `trace.json` and
  `letter.md`. Photo claims also get an annotated copy (plate stamp blurred, gitignored).

## Web app (main demo)

`python -m vericlaim serve` starts a local web app built on IBM's Carbon Design System. It is a
student prototype for the AXA HackShield Challenge 2026, not an AXA product, and it only shows demo
data. The space switcher at the top right (user icon, "Espace client") opens a panel with the three
spaces; it is marked "Demo — no sign-in" and has no login form. The FR / EN toggle sits next to it.
Direct links still work (`#/client`, `#/handler`, `#/audit`); the default landing page is the client space:

| View | For | What it shows |
|---|---|---|
| **Client** (French by default, English switch) | Policyholders | "File a claim" wizard (what happened, photos, repair quote, review), demo claims listed by what happened (claim number in grey), then "My claim": progress, result card (covered with the amount after the deductible and every policy clause that applies, not covered with the clause title, or "Additional check by our team" with the documents that would help), draft letter. Plain language only |
| **Claims handler** | Claims staff | Queue (filter by route, search, sort, "awaiting human decision" count) and a claim page: summary, blurred photos with detection boxes, repair quote, "What the system checked", risk indicators, decision and explanation, Approve / Override / Request documents with a required reason, audit log |
| **Technical audit** | The jury | The pipeline in the demo order (claim, specialist outputs, EvidenceStore, consistency and fraud, decision with clickable citations, validator, blind arbiter proof, writer, letter and trace) with the degraded cases; an Evaluation page with charts and table views; "How it works" |

The audit page's control panel: a **Claim** card (claim picker; explanation writer "Template | LLM
(local)", the LLM option disabled when no local Ollama answers) next to a **Live result** card
(status, route, eligible amount, rule, cited clauses, fraud score; a compact copy stays pinned under
the header once the card scrolls away). Below, **Degrade this claim**: one tile per degradation with
"Expected: …" computed by [eval/perturb.py](eval/perturb.py)'s own `_expectations` (the
perturbation evaluation's), and after a run "Obtained: …" with a check or a warning, from the same
`unmet()` check the evaluation uses; each tile reserves one line for it, so nothing moves. What was
applied, and any difference from the expectation, is listed under "Degradations applied" in section 1.
Nothing on the page restates a rule.

The rest of the page: the raw claim JSON wraps at the card width (first 12 lines, "Show more" below,
copy button inside the block); section 2 shows all five agents. Without a recording the audio card says "Ready — no voice
statement in this claim" (neutral, with a link to PHO-AUD-001, which has one); it warns only when a
recording was attached but could not be used; the decision's confidence has an "i" tip (it is the lowest
confidence among the cited evidences, not a calibrated probability); the draft letter, here and on the
client page, is rendered from its Markdown by a small safe renderer
([web/src/components/Markdown.tsx](web/src/components/Markdown.tsx), React elements only, no HTML).

If the audit page shows PHO-001's photo as "missing", the server answering is not running from a
checkout with `data/vehide/validation/` (for example another clone served on the default port 8000,
which the Vite dev server also proxies to). `tests/test_api.py` checks PHO-001 resolves its photo
whenever the VehiDE folder is present.

Rules the app enforces (tested in [tests/test_api.py](tests/test_api.py)):

- The client view is a **whitelist projection** ([api/views.py](api/views.py), texts in
  [api/i18n.py](api/i18n.py)): no fraud score, risk indicator, rule code, evidence ID or suspicion
  wording, in English or French. A fraud review reads "Additional check by our team".
- Client pages use plain language only: [tests/test_client_wording.py](tests/test_client_wording.py)
  scans every client string (API texts and the client pages of `web/src`, FR and EN) for technical
  words such as score, model, agent, YOLO, pipeline, citation, JSON, fraud, risk or clause codes.
- An **AI label** (Carbon `AILabel`) marks only AI-made content: the photo damage detection, and a
  letter or explanation rephrased by the optional Qwen writer. The decision itself has none: it
  comes from explicit rules.
- Claim titles ("Side impact while parking") come from one FR/EN table derived from the declared
  incident ([api/i18n.py](api/i18n.py) `INCIDENT_TITLES`): never the outcome, never a suspicion.
- The app name lives in one place, [vericlaim/brand.json](vericlaim/brand.json) (header, page titles,
  letter template, API title).
- Handlers always see "Risk indicators, not proof of fraud". Nothing is rejected automatically.
- Every handler action needs a reason and is appended to `runtime/audit_log.jsonl` (who, when,
  previous decision, new decision, reason). It never changes the pipeline outputs.
- Uploads are limited to 6 files of 10 MB (JPG/PNG photos, PDF/TXT quote, checked by content), saved
  under generated names in `runtime/claims/` (gitignored); attachments are served only from known
  claim folders, and photos only blurred.

### Client chat assistant

"Déclarer un sinistre" shows the form: that is the main path. The assistant is a **floating chat
bubble** on the client pages only (not the handler or audit spaces):

- **Launcher.** A round AXA-blue button with the white V mark, bottom right, labelled "Déclarer avec
  l'assistant" / "File with the assistant". Once per browser session a small tip says "Besoin
  d'aide ? Déclarez en discutant." (it can be closed and hides itself after 10 s). The pages keep
  6 rem of room at the bottom, so the launcher never hides "Suivant" or "Envoyer".
- **Panel.** A click opens a chat panel anchored bottom right (400 × 600 px, at most 80 % of the
  screen height) with the header "Assistant de déclaration", the "Données de démo" tag, and
  minimise and close buttons. Below 720 px it opens as a full-screen sheet. It is a labelled
  non-modal dialog: focus goes to the message box on open and back to the launcher on close, and
  Esc closes it. Minimise keeps a bar with the title at the bottom of the screen.
  The message list takes most of the panel (about 6 messages visible at 1280 px, 8 on a 375 px
  phone): the intro sentence shows until the first answer and then moves to an "i" button in the
  header; the message box takes the full width with small microphone and send icons (the send
  button is labelled "Répondre" for screen readers); quick replies and file buttons share one
  compact row; the footer keeps "Voir ma déclaration", "Vérifier et envoyer" and one short line.
- **Short and long answer lists.** Up to 4 suggested answers are buttons (Oui/Non, the 4 incident
  types, "Pas de photo"). A longer list is one type-ahead picker with a "Confirmer" button: the 7
  demo contracts (the form's contract pre-selected, n° 1 by default) and the damaged parts. A number
  typed in the picker or in the message box is checked the same way; an unknown number is asked
  again. Questions answered from a list or buttons carry no example; free-text questions (date,
  amount) keep theirs.
- **Contracts by formula, with a short number.** The client never sees the POL-* references of the
  organisers' data as the main label: each contract is "Contrat auto n° 1" / "Car policy no. 1"
  (one mapping, `POLICY_NUMBERS` in [api/i18n.py](api/i18n.py)). The picker
  ([web/src/components/policyPick.tsx](web/src/components/policyPick.tsx), the same in the form
  and the chat) groups them by formula, from policies.json `product`: **Tous risques** (n° 1, 2, 5,
  6, 7), **Dommages collision** (n° 3), **Au tiers** (n° 4). The group header says once what the
  formula covers ("Collision, vol, bris de glace"); each contract then shows only what differs (its
  deductible or "sans franchise", its start date when not 1 January) and "réf. POL-SYN-AUTO-001" in
  grey so a handler can match it. The chosen value reads "Tous risques · Contrat auto n° 1".
  Typing "1" (exactly that number) or a reference starting with "POL" selects it. The full
  description appears under the form's field, the review step shows the name and the reference,
  and "Mon dossier" reads "Votre contrat : Contrat auto n° 3 · Collision · franchise 750 € · …".
  Handler and audit pages keep the real reference (with "n° k" next to it on the handler page).
- **"I don't know my number".** Both pickers end with "Je ne connais pas mon numéro / autre
  contrat"; a reference typed that is not in the list is kept as typed. Either way the claim can be
  sent without a policy: the policy agent records "no policy could be resolved", so the existing
  rule R1 (C-03) sends it to a claims handler, never to an automatic decision. The client reads
  "Nous n'avons pas pu retrouver votre contrat : un gestionnaire va vérifier votre dossier et vous
  recontacter."
- **Live form.** The chat and the form edit the same draft. Each field the assistant fills is
  written into the form at once, with a light-blue background for about 1.5 s, and announced to
  screen readers ("Rempli par l'assistant : Montant demandé."). The client can type in the form
  while chatting: the form's values go to the chat (`POST /api/chat/sync`, 0.7 s after the last
  keystroke) without a message, except the next question when the form just answered the open
  one ("C'est noté, vous l'avez rempli dans le formulaire.").
- **State.** Closing the panel keeps the conversation until the claim is sent or the page reloads;
  the launcher then reads "Reprendre la conversation avec l'assistant". On "Mon dossier" the bubble
  starts a new declaration on the "Déclarer" page.

- The assistant asks one question at a time: policy (chosen from the demo list), date, what happened
  (in the client's own words), kind of incident, damaged parts, amount, photos and repair quote.
  Suggested answers are buttons ("Collision", "Oui" / "Non", "Pas de photo"); photos and the quote
  are added inside the chat, with the same file types, size limit and content checks as the form.
- Answers are read by rule-based parsers in [vericlaim/chat/parse.py](vericlaim/chat/parse.py), FR
  and EN:
  - dates: "14/10/2026", "14 octobre", "hier", "avant-hier", ISO;
  - amounts: "1 200 €", "1200 euros", "1,200 EUR";
  - incident types from keywords;
  - policy numbers.

  A date in the future or too far back, an amount of zero, or an answer with two dates or two
  amounts is never guessed: the assistant asks again, with an example.
- "Voir ma déclaration" in the panel shows a compact summary (each answer, or "à compléter"), for
  small screens where the form is hidden behind the sheet; the optional voice statement can be
  recorded there too ("Enregistrer ma voix").
- "Vérifier et envoyer" in the panel minimises it and opens the form's review step. Nothing is sent
  until the client clicks "Envoyer ma déclaration", which calls the same `/api/submit` and the same
  pipeline as the form. The chat never decides anything.
- The description sent with the claim is the client's own words, verbatim; damaged parts are shown
  to the handler only and do not feed the rules. The handler's claim page shows "Filed via the
  assistant" and the whole conversation in a collapsed accordion, "Conversation with the policyholder"
  (saved as `chat_transcript.json` in the claim's `runtime/` folder).
- **Without Ollama** (the default), everything above is rule-based: each reply takes a few
  milliseconds (tested under 300 ms).
- **With the LLM setting on** (`VERICLAIM_LLM=ollama`) and Ollama answering, Qwen2.5 3B is used for
  one thing only: reading date, incident type, damaged parts and amount out of a long description.
  - The client's text is wrapped as data and the model must return a strict JSON schema.
  - Every value goes through the same validators. A date or an amount is kept only if it is written
    in the client's words.
  - The values found fill the form and are marked "Relevé par IA — à vérifier" in the summary; the reply
    carries the AI label "Réponse aidée par IA — vérifiez les informations".
  - On CPU this takes about 4–13 s. After a 20 s timeout or any error, the assistant silently falls
    back to its usual questions.
  - `VERICLAIM_LLM_NUM_GPU=99` runs the model on the GPU; the default is CPU.
- A microphone button lets the client dictate an answer (see *Voice* below).

### Voice

Optional, local speech-to-text with [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
(Whisper `small` on CPU int8, or `medium` on the GPU in float16 when one is usable). Install it after
`requirements.txt`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt   # Windows
.venv/bin/python -m pip install -r requirements-voice.txt               # macOS / Linux
```

This installs faster-whisper; the model (~460 MB for `small`) downloads on the first dictation,
which therefore takes longer. Restart `serve` afterwards.

Without it, or with `VERICLAIM_VOICE=off`, `GET /api/capabilities` returns `voice: false` and the app
hides every microphone control; everything else works the same. The device and model are chosen
automatically: `medium` on cuda float16 when CTranslate2 sees a GPU and its CUDA libraries load,
otherwise `small` on CPU int8 (`/api/capabilities` reports `voice_model` and `voice_device`).
Settings override it: `VERICLAIM_WHISPER_DEVICE` (`cpu` / `cuda`), `VERICLAIM_WHISPER_MODEL`,
`VERICLAIM_WHISPER_COMPUTE`; `CUDA_VISIBLE_DEVICES=` or `-1` keeps everything on CPU.

Decoding: beam 5, temperature 0, word timestamps, and a short initial prompt in the speaker's
language ("Déclaration de sinistre automobile. Montants en euros, par exemple mille deux cents
euros. Dates comme hier, le 14 octobre." / its English version).

- **Dictation in the chat.** Click the microphone, speak (60 s at most, with a timer), click again.
  The text goes **into the message box**, labelled "Texte transcrit par IA — vérifiez avant
  d'envoyer"; the client corrects it and sends it, or not. Dictated messages are marked "dicté" in
  the transcript and read by the same parsers as typed text. The recording is deleted right after
  transcription.
- **Voice statement as evidence.** "Ajouter une déclaration vocale (facultatif)" in the form's
  documents step and next to the chat. The recording is kept only in the claim's folder. The audio
  agent ([vericlaim/agents/audio.py](vericlaim/agents/audio.py)) writes `ev-audio-*` evidences: the
  transcript with timestamped segments, and the date, amount, kind of incident and severity words it
  hears, each pointing at its segment.
- **Cross-checks that never accuse.** If the statement seems to differ from the form on the date,
  the amount, the kind of incident or the severity, the claim goes to **human review** (C-04), never
  to fraud review, and fraud weights do not change. The handler sees "The voice statement seems to
  differ from the form on: amount. Automatic transcription can be wrong: listen to the recording.",
  an audio player and the transcript with timestamps. Unclear segments are not compared
  (`audio_low_quality`). Claims without audio are unchanged: same decision metrics.
- **Word-confidence gate.** A spoken amount or date is compared with the form only when every word
  that carries the value (digits and number words such as "mille", "deux", "cents", "thousand";
  day, month and relative words such as "14", "octobre", "hier", "avant-hier") has a word
  probability of at least 0.6 (`MIN_WORD_PROBABILITY`). The currency word ("euros", "EUR", "€",
  "dollars") and filler words only locate the value and are not gated. Below that, nothing is
  flagged: the agent writes an
  `ev-audio-*-amount-unclear` (or `-date-unclear`) evidence and the handler reads "The amount is
  unclear in the recording: listen to it."
- **"Hier" needs a date to count from.** A web claim records when it was declared (`declared_at`:
  the first chat message when filed with the assistant, otherwise the submission time), so "hier"
  in the voice statement is compared with the form's incident date.
- **Plain human-review explanations.** The handler reads the actual reasons, e.g. "The voice
  statement differs from the form on: amount (form 1 200 EUR, voice 3 000 EUR). Automatic
  transcription can be wrong, so a person checks." A risk score is mentioned only when risk
  indicators made it medium; clause C-04 ("Fraud review") is quoted for what it says, and a voice
  difference is never presented as a fraud matter.
- **Synthetic test clips** in [data/demo-audio/](data/demo-audio) (Windows text-to-speech voices, no
  real person) and demo claims PHO-AUD-001..003. Measured with `python -m eval.audio_eval`
  ([results/audio/metrics.json](results/audio/metrics.json), "Voice" card on the evaluation page),
  language detected, three configurations (seconds per 8 s clip, mean of 3 runs after a warm-up):

  | Clip | small, CPU int8 | medium, GPU float16 | medium, CPU int8 | Expected |
  |---|---|---|---|---|
  | 1 FR, agrees with the form | WER 0.11, 5.5 s: **amount** (false: hears "2200") | 0.00, 1.1 s: none, amount unclear | 0.00, 36.0 s: none, amount unclear | none |
  | 2 FR, says 3 000 EUR | 0.00, 5.4 s: **amount** | 0.00, 0.8 s: **amount** | 0.00, 39.1 s: **amount** | amount |
  | 3 FR, "dégâts très importants" | 0.10, 5.9 s: **severity** and **amount** (false: hears "2200") | 0.00, 1.3 s: **severity** | 0.00, 43.1 s: **severity** | severity |
  | 4 EN, agrees with the form | 0.00, 5.9 s: none, amount unclear | 0.00, 1.0 s: none, amount unclear | 0.00, 41.9 s: none, amount unclear | none |
  | **Clips as expected** | **2 of 4** (mean WER 0.05, 5.7 s) | **4 of 4** (WER 0.00, 1.0 s) | **4 of 4** (WER 0.00, 40.0 s) | |

  The gate covers only the words that carry the value (one global rule, threshold 0.6, not tuned
  per clip; the expected labels are unchanged). `medium` now flags clip 2's real difference: it
  hears "3000" confidently, and the low "euros" (0.43) no longer holds it back. The cost, reported
  as is: `small` on CPU writes "2200 euros" for « mille deux cents euros » on clips 1 and 3 with a
  confident "2200" (0.84 on clip 1), so it raises a false amount difference on both. Each one only
  sends the claim to a person, who reads "Automatic transcription can be wrong: listen to the
  recording."; never a fraud review. With `medium`, amounts said in words (clips 1 and 4) often come
  out with a low-probability number word and are reported as unclear, not compared. The GPU makes
  `medium` usable for dictation (1.0 s per clip on an RTX 4060, 4.5 s to load); on CPU it takes
  about 40 s per clip here (timings on CPU vary with machine load), so the CPU default stays
  `small` and its false amount differences are a known limit. Every
  difference only ever asks for a human check, never a fraud review. These clips are clean
  text-to-speech: real calls (noise, accents, phone lines) will do worse. Common Voice
  ([DATASETS.md](DATASETS.md)) is the next test set.

### Screenshots

Screenshots of every page (desktop and phone, French and English) are in the PDF report ([docs/VeriClaim_Rapport_ExitCode.pdf](docs/VeriClaim_Rapport_ExitCode.pdf)); to try the app without installing anything, open the [online demo](https://vericlaim.happyriver-905cb280.spaincentral.azurecontainerapps.io/); to see the app itself, run `python -m vericlaim serve`. The header (AXA blue, 64 px) carries the event partners' logos (AXA, Centrale Casablanca, SecDojo) next to the app name: an event credit, not the app's brand.

**Phones.** The pages were checked on iPhone 13 (390 px), Pixel 7 (412 px) and a 360 px screen, in French and English. Below 672 px:
- **Header.** The V mark sits left, the language toggle and the space icon right. The partner logos move to a slim second row in the same AXA blue, so the header is 104 px tall.
- **Tabs.** The page tabs scroll sideways rather than wrap. "Cet espace est en anglais" stays on its own line.
- **Page width.** The page never scrolls sideways. The claims queue and the EvidenceStore become one card per row (label: value). The evaluation's data tables scroll inside their own box, with a "swipe sideways" hint. The raw JSON wraps.
- **Touch and text.** Fields and buttons are 48 px tall, icon buttons at least 44 px, text at least 14 px. Buttons are full width where it helps: the wizard (primary first) and the handler decision.
- **Evaluation.** KPI tiles are 2 per row, chart legends sit below the charts, and the chart's own title gives way to the card heading.
- **Audit.** The pinned live result shows only status, route and amount.
- **Assistant sheet.** It follows the visual viewport, so the message box stays above the phone keyboard.

Stack: FastAPI 0.166 + uvicorn 0.56
(API, [api/](api)), React 19, TypeScript 5.9, Vite 8, `@carbon/react` 1.122, `@carbon/styles`
1.121, `@carbon/charts-react` 1.27, IBM Plex from local packages ([web/](web), exact versions in
`web/package-lock.json`). To change the front-end: `cd web && npm ci && npm run build` (Node 18+),
or `npm run dev` with `python -m vericlaim serve` running.

## Architecture

```mermaid
flowchart LR
    IN[Claim folder<br/>form, estimate, photos, policy] --> INT[Intake<br/>format A / B, file checks]
    INT --> FA[Form agent]
    INT --> DA[Document agent]
    INT --> IA[Image agent<br/>YOLO11s or SVG text]
    INT --> PA[Policy agent]
    INT --> AU[Audio agent<br/>faster-whisper, optional]
    CT[Contract clauses<br/>C-01..C-05] --> ES
    FA & DA & IA & PA & AU -- in parallel, merged in fixed order --> ES[(EvidenceStore<br/>JSON schema)]
    ES --> CO[Consistency audit]
    ES --> FR[Fraud score]
    CO & FR --> ES2[(Validated EvidenceStore)]
    ES2 --> AR[Blind arbiter<br/>rules R1-R7]
    AR --> VA{Citation validator}
    VA -- invalid, max 2 regenerations --> AR
    VA -- still invalid --> HR[Human review]
    VA -- valid --> D{Route}
    D --> AUTO[Automatic<br/>covered / not covered]
    D --> HR
    D --> FRV[Fraud review]
    AUTO & HR & FRV --> OUT[results/claim_id/<br/>decision, evidence store, trace, draft letter]
```

| Component | What it does | File |
|---|---|---|
| Orchestrator | Fixed-order pipeline; the five agents run in parallel after intake (one thread each, 180 s per-agent timeout, results merged in the fixed agent order so the EvidenceStore is identical to a sequential run; `VERICLAIM_PARALLEL=0` turns it off). Every step is timed and wrapped; a failure or timeout becomes an error state, never a crash. The audit page draws the trace as a timeline | [vericlaim/orchestrator.py](vericlaim/orchestrator.py) |
| Intake | Loads format A (one nested claim) and format B (claims array + policies.json); checks attachments | [vericlaim/intake.py](vericlaim/intake.py) |
| Form agent | Declared fields → `ev-form-*` evidences (date, type, description, amount) | [vericlaim/agents/form.py](vericlaim/agents/form.py) |
| Document agent | Repair estimate (.txt / .pdf) → amount, date and zone (`ev-pdf-*`) | [vericlaim/agents/document.py](vericlaim/agents/document.py) |
| Image agent | Photo → YOLO11s detections; SVG illustration → its embedded text (`ev-image-*`) | [vericlaim/agents/image.py](vericlaim/agents/image.py), [vericlaim/vision.py](vericlaim/vision.py) |
| Policy agent | Policy period, coverage, deductible (`ev-policy-*`) | [vericlaim/agents/policy.py](vericlaim/agents/policy.py) |
| Audio agent | Optional voice statement → transcript with timestamped segments, and the date, amount, kind of incident and severity words heard (`ev-audio-*`); skipped when there is no recording | [vericlaim/agents/audio.py](vericlaim/agents/audio.py), [vericlaim/chat/voice.py](vericlaim/chat/voice.py) |
| Contract | Parses clauses C-01 to C-05, BM25 retrieval, clause evidences (`ev-contract-c-0X`) | [vericlaim/contract.py](vericlaim/contract.py) |
| EvidenceStore | Pydantic models + JSON-schema validation, unique IDs | [vericlaim/models.py](vericlaim/models.py), [vericlaim/evidence.py](vericlaim/evidence.py), [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json) |
| Facts | Typed facts and cross-source findings read from the store (shared by consistency, fraud and arbiter) | [vericlaim/facts.py](vericlaim/facts.py) |
| Consistency | Status consistent / ambiguous / inconsistent, with the evidence IDs of each issue | [vericlaim/consistency.py](vericlaim/consistency.py) |
| Fraud score | Weighted risk indicators, capped at 1.0 | [vericlaim/fraud.py](vericlaim/fraud.py) |
| Blind arbiter | Rules R1–R7 over the EvidenceStore and clause texts only | [vericlaim/arbiter.py](vericlaim/arbiter.py) |
| Citation validator | Rejects unknown `ev-*` / `C-0X` or missing required clauses; regenerates, then forces human review | [vericlaim/validator.py](vericlaim/validator.py) |
| Citation support (metric) | Checks that cited evidence actually supports the rule's conclusion | [vericlaim/traceability.py](vericlaim/traceability.py) |
| Draft letter | Template letter per outcome, marked DRAFT, neutral wording | [vericlaim/letter.py](vericlaim/letter.py) |
| CLI | `run`, `run-all`, `evaluate` | [vericlaim/cli.py](vericlaim/cli.py) |
| Evaluation | Hidden splits, perturbations, metrics and figures | [eval/evaluate.py](eval/evaluate.py), [eval/generate_hidden.py](eval/generate_hidden.py), [eval/perturb.py](eval/perturb.py) |
| Web app | Carbon front-end (client, handler, technical audit) over a local FastAPI | [web/](web), [api/](api) |
| Chat assistant | Rule-based conversation that fills the same draft as the form (FR/EN parsers, optional local LLM field reader) | [vericlaim/chat/](vericlaim/chat), [api/chat.py](api/chat.py) |

Design document and decisions: [docs/design.md](docs/design.md).

## Deterministic vs probabilistic

| Part | Kind |
|---|---|
| YOLO11s damage detector (image agent, raster photos only) | **Probabilistic**: a learned model with confidence scores, threshold 0.25 |
| faster-whisper speech-to-text (audio agent, optional voice statement) | **Probabilistic**: segment and word probabilities; spoken values under 0.6 are "unclear" and never compared |
| Intake, form / document / policy agents, value extraction from a transcript, SVG text reader, contract retrieval (BM25), consistency, fraud score, arbiter, validator, letter | **Deterministic**: rules and parsers, same input → same output |
| Parallel agents | **Deterministic output**: results merged in a fixed order; identical to a sequential run on every evaluation claim (`tests/test_parallel.py`) |

There is **no LLM anywhere in the decision path**. The arbiter is a pure function `decide(store, clauses)`.
The optional explanation writer runs only after the decision is final and only adds text fields
(see [Models and services](#models-and-services)).
The detector's and the transcriber's outputs enter the decision only as `ev-image-*` / `ev-audio-*`
evidences, with their confidence, like any other evidence.

## Decision rules

Rules are tried in order and the first match wins ([vericlaim/arbiter.py](vericlaim/arbiter.py)).
The validator checks the clauses each rule must cite ([vericlaim/validator.py](vericlaim/validator.py)).

| Rule | Condition | Outcome | Cites |
|---|---|---|---|
| R1 `R1_blocking_error` | Any error state on the store (missing file, unreadable document, failed step, or an input check below) | undetermined, human review, fraud `unknown` | C-03 |
| R2 `R2_excluded` | Incident type excluded (mechanical failure, breakdown, engine failure) | not covered, automatic | C-02 |
| R2 `R2_not_in_coverage` | Incident type needs a coverage the policy does not list | not covered, automatic | C-01 |
| R3 `R3_outside_period` | Incident date outside the policy period | not covered, automatic | C-01 |
| R3 `R3_period_unknown` / `R3_coverage_unknown` | Period, date or coverage cannot be verified | undetermined, human review | C-01 |
| R4 `R4_missing_evidence` | Required evidence missing: an incident description always; for a collision, also an image showing damage and an applicable repair estimate amount | undetermined, human review, fraud `unknown` | C-03 |
| R5 `R5_fraud_review` | Material contradiction, or fraud score ≥ 0.50 | undetermined, fraud review | C-01, C-04 |
| R6 `R6_human_review` | Fraud risk medium (0.25–0.50), or consistency ambiguous | undetermined, human review | C-04 |
| R7 `R7_no_estimate` | Covered, but no applicable estimate amount | undetermined, human review | C-03 |
| R7 `R7_covered` | Otherwise | covered, automatic; eligible = min(estimate, declared) − deductible, floored at 0 | C-01, C-05 |

**Fraud-risk indicators** ([vericlaim/fraud.py](vericlaim/fraud.py), [vericlaim/facts.py](vericlaim/facts.py)).
The score is the sum of the indicators found, capped at 1.0.

| Indicator | Condition | Weight | Consistency severity |
|---|---|---|---|
| `estimate_before_incident` | Repair estimate dated before the incident | 0.35 | material |
| `amount_gap` | Declared amount > 1.5 × estimate total | 0.30 | material |
| `estimates_disagree` | Several repair estimates whose amounts differ by more than 10% (largest > 1.10 × smallest) or whose dates differ; cites every estimate amount and date | 0.30 (as `amount_gap`: the documents do not support one amount) | material |
| `severity_mismatch` | Description uses severity words ("major", "severe", …) but the images show at most one moderate damage zone or region | 0.20 | minor |
| `collision_no_visible_damage` | Collision declared, no image shows damage | 0.15 | minor |
| `early_incident` | Incident within 30 days of the policy start | 0.10 | not a consistency issue |
| `late_declaration` | Declared more than 30 days after the incident (format A only) | 0.10 | minor |

- **Risk labels:**
  - **low** below 0.25;
  - **medium** from 0.25 to below 0.50, which goes to human review (R6);
  - **high** at 0.50 or above, which goes to fraud review (R5);
  - **unknown** when required evidence is missing.
- **Consistency:** any material issue makes the claim "inconsistent", which goes to fraud review
  (R5). A declaration dated before the incident is also material, with no fraud weight; since
  intake also records it as "incident date in the future" (`invalid_input`), such a claim goes to
  human review under R1 first. An
  estimate unrelated to the incident is "not applicable": an informational issue with no fraud
  weight.
- **Wording:** every indicator is worded as a "risk indicator", never as proof
  ([docs/ETHICS.md](docs/ETHICS.md)).

**Input checks at intake** ([vericlaim/intake.py](vericlaim/intake.py)). None of them can produce an
automatic outcome:

| Input | Accepted / result |
|---|---|
| `incident.date`, policy `effective_from` / `effective_to` | ISO date, ISO datetime (its date part, as written), `dd/mm/yyyy` or `dd-mm-yyyy`, always read **day first**. An impossible date (`2026-02-30`) rejects the claim (`invalid_input`); an unreadable policy date is ignored with a warning |
| Policy with `effective_from` after `effective_to` | Warning "invalid policy period"; the period is unknown → R3 `R3_period_unknown` (human review, C-01), never an automatic refusal |
| Incident date after `declared_at`, or after the processing date (today) | `invalid_input` "incident date in the future" → R1 |
| Declared amount `inf` / `nan` (or a number too large for a float) | Claim rejected, `invalid_input` |
| Declared amount 0 | Treated as missing, with a warning and `needs_human_review` → R1 |
| Attachment that resolves outside the claim file's folder (absolute path, `..`) | `invalid_input` "attachment outside the claim folder"; the file is never opened → R1. Allowed roots outside the folder: `data/vehide` (demo photo claims) and `data/sample-claim` (the official synthetic dataset's `../sample-claim/...` paths). `VERICLAIM_ATTACHMENT_ROOTS` replaces the list (folders separated by `;` on Windows, `:` elsewhere, relative to the repository or absolute; empty = claim folder only) |

## Results

Full report: [results/metrics.md](results/metrics.md) (machine-readable:
[results/metrics.json](results/metrics.json)). Protocol: [docs/eval-protocol.md](docs/eval-protocol.md).
History: [docs/eval-log.md](docs/eval-log.md).

### Decisions

| Set | Claims | All fields match | Note |
|---|---|---|---|
| 4 synthetic cases (`run-all`) | 4 | **4/4** | [results/synthetic_results.json](results/synthetic_results.json) |
| Dev (4 synthetic + sample claim) | 5 | 100.0% (5/5) | used to build the rules |
| Hidden v1, old extractor | 70 | **95.7% (67/70)** | first honest number, frozen in [results/eval_v1/metrics.json](results/eval_v1/metrics.json) |
| Hidden v1, new extractor | 70 | 100.0% | *not independent*: the extractor was changed after seeing the 3 v1 failures |
| Hidden v2, new extractor | 70 | **100.0% (70/70)** | **the independent number**: generated before the change, never tuned on |

"All fields match" means the decision, route and fraud-risk label all match the expected label.

| Metric (hidden v2 unless stated) | Value |
|---|---|
| Decision / route / fraud-risk label accuracy | 100.0% / 100.0% / 100.0% |
| Human-review rate, any non-automatic route (predicted = expected) | 40.0% (16 human review + 12 fraud review of 70) |
| Eligible amount exact match | 100.0% |
| Invalid-citation rate (must be 0) | **0.0%** on dev, v1 and v2 |
| Cited evidence that exists | 100.0% |
| Citations supporting the conclusion | **100.0%** on dev (5/5), v1 (70/70), v2 (70/70) and perturbations (116/116) |
| Fraud review (positive = `fraud_review`), P / R / F1 | 100.0% / 100.0% / 100.0% (TP 12, FP 0, FN 0, TN 58); same on v1 |
| Perturbations (9 types, 14 base claims) | **116/116** pass, 100% usable state, 100% explained |
| Estimate amount / date / zone extracted exactly | 100.0% / 100.0% / **43.8%** (zone gap, see Limits) |
| Schema errors, citation regenerations, forced reviews | 0, 0, 0 |

Figures: [route confusion (v2)](results/figures/route_confusion_hidden_v2.png) ·
[fraud score histogram](results/figures/fraud_score_histogram.png) ·
[latency per step](results/figures/latency_per_step.png)

### Latency and cost

| Measurement | Value | Context |
|---|---|---|
| Pipeline per claim, mean / p95 | 9.51 / 15.43 ms | 145 synthetic claims (dev + v1 + v2), CPU, warm caches; SVG images, so no YOLO inference ([results/metrics.md](results/metrics.md)) |
| Sequential vs parallel agents | no gain on these claims | CLM-SYN-001 4.2 vs 5.1 ms, PHO-001 83.5 vs 85.7 ms, PHO-AUD-001 6.72 vs 6.72 s (mean): one agent dominates each run ([docs/eval-log.md](docs/eval-log.md)) |
| YOLO per photo, separate benchmark, mean / p95 | 85.3 / 105.7 ms | earlier single-model benchmark: 50 VehiDE test photos after 3 warm-up runs, CPU, imgsz 640, 8 threads, includes JPEG decode ([results/vision/latency_cpu.json](results/vision/latency_cpu.json)) |
| YOLO per photo, 3-model comparison, mean / p95 | 0.103 / 0.120 s | Ultralytics predict, 5 warm-up runs, 50 test photos, CPU (see the vision section below) |
| Web app, once at start | ~1.5 s model load + ~1.2 s warm-up | `serve` warms the detector up at start (`/api/health` reports it); recorded in `trace.json` under `vision.timing` |
| Web app, per photo after warm-up | ~80–150 ms inference; ~90–250 ms for a whole photo claim | PHO-001 / PHO-002 |
| Voice statement, per 8 s clip | 5.7 s (small, CPU) / 1.0 s (medium, GPU) | [results/audio/metrics.json](results/audio/metrics.json) |
| API cost per claim | **0 EUR** | no external API; the optional LLM writer is local (Ollama) |

The separate YOLO benchmark was measured on one laptop CPU (Intel, 8 torch threads) **while a GPU
training run was using the same machine**, so it may be pessimistic.

### Vision: YOLO11s on the VehiDE test split

| Box level (test split, 1,162 photos) | mAP50 | mAP50-95 | Precision | Recall |
|---|---:|---:|---:|---:|
| all classes | **0.476** | **0.301** | 0.565 | 0.466 |

| Class | AP50 | AP50-95 | Image-level F1 (class present) |
|---|---:|---:|---:|
| scratch | 0.298 | 0.168 | 0.773 |
| dent | 0.311 | 0.137 | 0.628 |
| crack | 0.275 | 0.168 | 0.635 |
| missing_part | 0.634 | 0.463 | 0.814 |
| broken_lamp | 0.525 | 0.295 | 0.767 |
| puncture | 0.451 | 0.267 | 0.657 |
| broken_glass | 0.838 | 0.608 | 0.901 |

- **Image level, damage present (1,161 photos, threshold 0.25):** recall **89.8%**, F1 0.946.
  Precision is 1.0 but not meaningful, because every test photo shows damage.
- **Sources:** [results/vision/test_metrics.json](results/vision/test_metrics.json),
  [results/vision/image_level_metrics.json](results/vision/image_level_metrics.json),
  [models/README.md](models/README.md).

#### Three detectors on the same test split

| Test split, 1,162 photos | mAP50 | mAP50-95 | Precision | Recall | CPU mean / p95 per photo | GPU | Size |
|---|---:|---:|---:|---:|---:|---:|---:|
| **YOLO11s @ 640 (shipped)** | 0.476 | **0.301** | 0.565 | **0.466** | **0.103 / 0.120 s** | 4.7 ms | 19 MB |
| YOLO11s @ 896 | **0.478** | 0.295 | **0.588** | 0.456 | 0.174 / 0.219 s | 8.7 ms | 19 MB |
| YOLO11m @ 896 | 0.471 | 0.292 | 0.574 | 0.444 | 0.455 / 0.504 s | 19.8 ms | 40.5 MB |

| mAP50 per class | scratch | dent | crack | missing part | broken lamp | puncture | broken glass |
|---|---:|---:|---:|---:|---:|---:|---:|
| YOLO11s @ 640 | 0.298 | **0.311** | 0.275 | **0.634** | **0.525** | 0.451 | **0.838** |
| YOLO11s @ 896 | 0.309 | **0.311** | **0.301** | 0.613 | 0.522 | **0.463** | 0.825 |
| YOLO11m @ 896 | **0.331** | 0.284 | 0.285 | 0.606 | 0.519 | 0.456 | 0.818 |

CPU latency for the comparison: Ultralytics predict, batch 1, 5 warm-up runs, then 50 test images, `device=cpu`, Intel Core i5 (13th gen), the same protocol for the three models.

**Decision: keep YOLO11s @ 640.** Same overall accuracy, the best box precision (mAP50-95) and the best results on large damage (missing part, broken glass), which drives the severity checks; and the fastest on CPU (0.103 s per photo vs 0.174 s and 0.455 s).

**Finding:** 896 px input helps thin or small damage (YOLO11s @ 896: crack +2.6, puncture +1.2, scratch +1.1 mAP50 points; YOLO11m @ 896 is the best on scratches, +3.3) but loses on large damage (missing part -2.1 to -2.8, broken glass -1.3 to -2.0) and costs more CPU time. The bigger model did not help overall.

Source: [results/vision/model_comparison.json](results/vision/model_comparison.json)
(`python -m eval.model_comparison`); also on the web app's Evaluation page.

**Demo photo claims** ([data/demo-photo-claims/](data/demo-photo-claims/README.md); expected
outcomes written before the first run):

| Claim | Expected | Got |
|---|---|---|
| PHO-001, one clear dent | covered, automatic, C-01 + C-05, 1000 EUR | same (dent 0.74, moderate) |
| PHO-002, "major damage" text, small scratch | human review under C-04 (severity mismatch) | human review under **C-03**: the 1.4% scratch was not detected (a reported miss) |
| PHO-003, photo missing | human review, C-03, `invalid_input` | same |

## Example decision

[results/example-decision.json](results/example-decision.json) (CLM-SYN-001):

```json
{
  "claim_id": "CLM-SYN-001",
  "decision": "covered",
  "coverage_decision": "covered",
  "route": "automatic",
  "fraud_score": 0.0,
  "fraud_risk": "low",
  "fraud_signals": [],
  "eligible_amount_eur": 1550.0,
  "citations": [
    "ev-form-incident-date",
    "ev-form-incident-type",
    "ev-policy-period",
    "ev-policy-coverage",
    "ev-pdf-estimate-amount",
    "ev-form-declared-amount",
    "ev-policy-deductible",
    "ev-image-damage-left-side",
    "ev-contract-c-01",
    "ev-contract-c-05",
    "C-01",
    "C-05"
  ],
  "confidence": 0.6,
  "needs_human_review": false,
  "explanation": "Covered: the incident date 2026-11-17 (ev-form-incident-date) is within the policy period 2026-01-01 to 2026-12-31 (ev-policy-period), 'collision_damage' is covered (ev-policy-coverage) and the evidence is consistent (C-01 (Collision damage)). Eligible amount = min(estimate 1850 EUR (ev-pdf-estimate-amount), declared 1850 EUR (ev-form-declared-amount)) - deductible 300 EUR (ev-policy-deductible) = 1550 EUR (C-05 (Deductible)).",
  "rule_fired": "R7_covered",
  "error_states": []
}
```

The confidence is the lowest confidence among the cited evidences. Here it is 0.6 because the
synthetic image is an SVG, whose text reader is capped at 0.6.

## Datasets and licences

- **Repository data is synthetic:**
  - the sample claim, the 4 synthetic cases, the hidden splits v1 and v2 (generated by
    [eval/generate_hidden.py](eval/generate_hidden.py)) and the demo photo-claim forms and estimates;
  - no real people, vehicles, addresses or signatures.
- **VehiDE**, used to fine-tune and test the detector:
  - source: [Kaggle, hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection),
    which states the **Apache 2.0** licence;
  - download steps: [data/vehide/README.md](data/vehide/README.md);
  - **images are never committed**. Photos shown in the app or written as annotated copies have the
    licence-plate stamp blurred ([docs/privacy.md](docs/privacy.md)).
- **No personal data and no secrets** are in the repository.

## Licences

Checked on 2026-12-10 from the installed package metadata, `node_modules/*/package.json`, the local
model cards and `ollama show qwen2.5:3b --license`. Full table (name, version, licence, link, how
we use it): [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

- **No LICENSE file for this repository**, on purpose: the base repository belongs to the hackathon
  organisers, so the team does not choose its licence.
- **Ultralytics (AGPL-3.0)** and our weights derived from it (`models/damage_yolo11s.pt`): fine for
  this open prototype; a closed production service needs an Ultralytics Enterprise licence or a
  detector under a permissive licence.
- **Qwen2.5 3B: Qwen Research License**, non-commercial only (as `ollama show` reports). It is
  optional and never decides; production would use a model under Apache-2.0.
- **VehiDE (Apache 2.0)**: attribution given here and in [models/README.md](models/README.md);
  images are never committed (the app shows a VehiDE photo only with the plate stamp blurred).
- **Voice:** faster-whisper and CTranslate2 are MIT; the `Systran/faster-whisper-small` model card
  says MIT (the original `openai/whisper-small` card says Apache-2.0); PyAV bundles FFmpeg (LGPL).
- **Everything else is permissive:**
  - Python: FastAPI, pydantic, jsonschema and typer are MIT; uvicorn, starlette, httpx, pypdf,
    pandas, torch and numpy are BSD; python-multipart, rank_bm25 and OpenCV are
    Apache-2.0; Pillow is MIT-CMU.
  - Web: React, Vite and Sass are MIT; the Carbon packages and TypeScript are Apache-2.0; d3 is
    ISC; IBM Plex is under the SIL Open Font License 1.1.
  - Ollama is MIT according to its repository; it is installed separately.
- **Partner logos** (AXA, Centrale Casablanca, SecDojo) are trademarks of their owners, shown
  unmodified only as event credit.

## Models and services

| Item | Detail |
|---|---|
| Damage detector | Ultralytics **YOLO11s**, COCO-pretrained, fine-tuned on VehiDE (7 classes, imgsz 640, 40 epochs): [models/damage_yolo11s.pt](models/damage_yolo11s.pt), card in [models/README.md](models/README.md) |
| Speech-to-text (optional) | [faster-whisper](https://github.com/SYSTRAN/faster-whisper): Whisper `small` on CPU int8 by default, `medium` on a GPU in float16 when one is usable; local, see *Voice* |
| Contract retrieval | BM25 (`rank_bm25`), local |
| LLM (optional, off by default) | **Qwen2.5 3B** (`qwen2.5:3b`, Q4) through a local [Ollama](https://ollama.com) server, **CPU only by default**. Rewrites the final decision into `explanation_natural` and a draft `letter_natural.md`; never decides. Enable with `--llm` (or `VERICLAIM_LLM=ollama`, or "Explanation writer: LLM (local)" on the audit page). Settings: `VERICLAIM_LLM_MODEL` (default `qwen2.5:3b`), `VERICLAIM_LLM_NUM_GPU` (Ollama `num_gpu`: GPU layers; default `0` = CPU only, set e.g. `99` to run on the GPU when no training is running), `VERICLAIM_LLM_URL` (default `http://localhost:11434`). Temperature 0, fixed seed, 60 s timeout per call. Every output is validated (citation IDs, required clauses, numbers and dates present in the input, forbidden wording, DRAFT marking), regenerated at most twice with the reasons, else the template is kept. Measured in [results/metrics.md](results/metrics.md#explanation-writer-optional-llm) |
| External APIs / cloud services | **None** while processing a claim: everything runs locally. Optional hosting on Azure Container Apps (the same app in one container): [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |

## Limits

- **SVG images are read as text.** The synthetic claims' images are SVG files read through their
  embedded text, not by vision. Their confidence is capped at 0.6, and every synthetic-set figure
  above uses this fallback.
- **The detector is weak on subtle damage.** AP50 is 0.27–0.31 on cracks, dents and scratches, and
  about 1 damaged photo in 10 gets no detection at all (image-level recall 89.8%). PHO-002 is a
  real example: its 1.4% scratch was missed, so the claim went to human review for "no image shows
  damage" (C-03) instead of the severity mismatch (C-04).
- **False-alarm rate: not measured.** Every VehiDE test photo shows damage, so the detector's rate
  of false alarms on undamaged cars is unknown.
- **Zone extraction gap.** The estimate zone is read only from a "Zone:" / "Damaged area:" line. It
  fails on the new v2 layouts (43.8% on v2). Decisions are unaffected on v2, but a body-work
  estimate on a non-body incident in those layouts would not be flagged. Reported, not fixed: no
  tuning on v2.
- **No claim history.** C-04 mentions history, but the fraud score only uses signals from within
  one claim.
- **The labels are circular.** Hidden labels come from templates written against the same contract
  the rules implement. 100% shows the rules are implemented as specified, not that they generalise
  to real claims.
- **Languages: French and English only.** Lexicons and estimate parsers cover only these; real PDFs
  and scans (OCR) are not covered.
- **Decision regeneration is a no-op; text regeneration is not.** With the rule-based arbiter, a
  decision regeneration returns the same draft, so an invalid decision citation ends in forced human
  review. Regeneration does matter for the optional LLM writer: a rejected text is regenerated with
  the validator's reasons (at most twice), then the template is kept.
- **The LLM writer's facts are checked only partly.** The validator checks IDs, required clauses,
  numbers, dates and wording, not every non-numeric statement (e.g. a damage location the evidence
  does not state). The LLM text is a draft for a human, never the canonical explanation. On this
  laptop's CPU it takes about 32 s per attempt (64 s per claim on average, p95 119 s); 29% of texts
  pass on the first try, 88% after regeneration, 12% fall back to the template (mostly a missing
  required clause), measured on 24 claims.
- **Voice is tested on 4 clean synthetic clips only.** Whisper `small` on CPU hears a confident
  "2200" for « mille deux cents » and raises a false amount difference (2/4 clips as expected;
  `medium` on a GPU: 4/4). A difference only ever asks for a human check. Real calls (noise,
  accents, phone lines) are not measured.
- **Parallel agents do not speed these claims up.** One agent dominates each run (YOLO or Whisper);
  the parallel run's value is the per-agent time limit and slow agents overlapping on bigger claims.
- **Late declaration is only tested on format A.** Format B has no declaration date.
- **Numeric dates are read day first.** `05/01/2026` is 5 January. A US-style `01/15/2026` is
  rejected (no month 15), but `01/05/2026` meant as 5 January is read as 1 May.
- **Several estimates are only compared with each other.** The eligible amount, the amount gap and
  the "estimate before incident" check still use the first estimate document; a disagreement
  between estimates sends the claim to fraud review, so no amount is computed from conflicting
  documents.
- **"Future" uses the local clock.** The processing date is the machine's date; `evaluate` fixes it
  at 2026-12-10 so the metrics do not change with the day they are computed.

## Project structure

```text
api/                    Local web API (FastAPI): client-safe and handler views, audit log, uploads, demo runs and blind-arbiter proof (api/demo.py)
contracts/              EvidenceStore JSON schema (organizers' contract)
data/sample-claim/      Organizers' synthetic sample claim (format A)
data/synthetic-dataset/ The 4 synthetic cases, policies, contract clauses, expected results
data/hidden-eval/       Hidden split v1 (70 claims, seed 2026, frozen)
data/hidden-eval-v2/    Hidden split v2 (70 claims, seed 2027, the independent test)
data/demo-photo-claims/ 3 claims that reference VehiDE test photos (photos not committed)
data/demo-audio/        4 synthetic voice clips (Windows text-to-speech) and claims PHO-AUD-001..003
data/vehide/            VehiDE download instructions (images are gitignored)
deploy/                 Container image and Azure Container Apps script (docs/DEPLOYMENT.md)
docs/                   Design, defence Q&A, ethics, privacy, evaluation protocol and log, run, GPU and deployment guides
eval/                   Evaluation harness, hidden-split generator, perturbations, vision metrics
models/                 Fine-tuned YOLO11s weights and model card
results/                Per-claim outputs, metrics.md/json, figures, vision and voice metrics, frozen v1 metrics
tests/                  pytest suite, 590 tests (cases, blind arbiter, validator, perturbations, parallel = sequential, vision, voice, chat, web API)
training/               VehiDE → YOLO conversion, training and test-evaluation scripts
vericlaim/              The pipeline package (5 agents, parallel orchestrator, EvidenceStore, consistency, fraud, arbiter, validator, chat)
web/                    Carbon web app source (React + TypeScript) and its committed build (web/dist)
```
