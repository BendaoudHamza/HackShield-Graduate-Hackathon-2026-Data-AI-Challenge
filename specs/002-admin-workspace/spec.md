# 002: Admin workspace (review portal)

Phase: specify (see `skills/vericlaim-specify/SKILL.md`). Status: agreed by the team member who owns it (31 design
questions answered on 10 Dec 2026); phase A is being built.

## Goal

The brief's advanced level asks for a **review portal** and an **evaluation dashboard** ("portail de revue et
tableau de bord d'évaluation"), and the demo must show, for a normal and a suspect claim, the evidence used, the
decision, the fraud score and the known limits. Today the only screen is the customer portal: the insurer side
can see nothing without SQL.

The admin workspace is the insurer side of the same Next.js app, at `/admin`. It shows every claim with what each
agent found, the policies and the general conditions clause by clause, and how the agents are running. Later it
becomes the desk where a person confirms or overrides the arbiter's proposal and signs the letter.

The workspace **reads and records; it never decides**. Decisions stay with the arbiter (plan section 4). A human
action is stored next to the arbiter's record, never on top of it.

## Phases

| Phase | What it adds | Depends on |
|---|---|---|
| **A (this build)** | role picker, claims list, claim page with today's data, policies and clauses, operations figures, re-run an agent, reset demo, add a policy, upload a Markdown contract | nothing new |
| B | decision header, consistency table, fraud signals, citations with quotes, the two queues, review actions (`reviews` table), letter drafts, the policy RAG views | fraud scorer, consistency auditor, arbiter, policy RAG (own specs) |
| C | evaluation tab (saved runs) | `scripts/run_eval.py` |
| later | customer status page (claim id → status and documents asked for) | A and B |

## Roles (no login)

`/admin` opens on three buttons. The choice is kept in the browser and sent with every request as the header
`X-VeriClaim-Role`. There is no password: this is a role switch for a local demo, **not security**, and the README
says so (known limit).

| Role | Header value | Home | Can do (A) | Can do (B) |
|---|---|---|---|---|
| Claims handler | `claims_handler` | claims in `human_review` | read | confirm, override, ask for documents, sign letters |
| Fraud analyst | `fraud_analyst` | claims in `fraud_review` (empty until B) | read | clear or confirm a suspicion; never approve a payment |
| Admin | `admin` | all claims | read, add a policy, upload a contract, re-run an agent, reset the demo | same |

The API checks the role for every **action** (403 otherwise). Reading is open to the three roles. In phase B a
person also types their name (`X-VeriClaim-Reviewer`) when they sign; it is stored with the role and the time.

## In scope (phase A)

- The role picker and a layout with a navigation that depends on the role.
- **Claims list**: every claim with its status, error state, missing documents, number of evidence records and
  the last run of each agent; filter by status.
- **Claim page**: the form (policy, date, type, place, amount, description); the step 1 result; the files (type,
  quality, size); each photo with the stored damage boxes drawn on it and labelled (for example "dent · right
  fender · 0.82"); each document with the fields the document model read, its confidence and its failed checks;
  every evidence record (id, source, sentence, confidence); every agent run with its errors.
- **Policies page**: the policies (dates, guarantees, deductible, contract version) and a form to add one (Admin).
- **Contract page**: the versions of the general conditions and their clauses, read-only; uploading a Markdown
  contract creates the next version (Admin).
- **Operations page**: per agent, runs, failures, mean time and last errors; claims by status; re-run an agent on
  one claim and reset the demo (Admin).
- Clauses stored in Postgres, loaded by `vericlaim-load` from
  `data/synthetic-dataset/contracts/auto-policy-synthetic.md`.

## Out of scope

- Login, accounts, passwords (known limit; never with real data).
- Editing an existing clause or policy. Changes are new versions (contract) or new policies.
- PDF contract upload (splitting a PDF into clauses reliably is its own project).
- Drawing the panel outlines on photos: they are not stored, only the panel name and side are.
- Everything in phases B, C and later.

## Inputs

| Read from | What |
|---|---|
| `claims`, `attachment_files` | form fields, step 1 result, file bytes and checks |
| `evidences`, `agent_runs` | every agent's records and runs (`ev-image-*`, `ev-pdf-*`) |
| `document_extractions` | the fields read in each document (existing `GET /claims/{id}/documents`) |
| `policies` | the customer's policy |
| `data/synthetic-dataset/contracts/auto-policy-synthetic.md` | the general conditions, version 1 |

## Outputs

### New tables

| Table | Columns | Notes |
|---|---|---|
| `contract_versions` | `version` (pk, 1, 2...), `title`, `source_name`, `sha256`, `created_at` | one row per uploaded or loaded contract |
| `clauses` | `version`, `clause_id` (pk together), `title`, `text`, `position` | one row per `## Clause C-xx - Title` section |

`policies` gets `contract_version` (default 1): a claim is judged under the version its policy was signed under,
not the latest one. `agent_runs` gets `seconds` (nullable) so the operations page can show time per agent.

A Markdown contract is split on its `## Clause <id> - <title>` headings; the text is everything up to the next
heading. A file with no clause, a repeated clause id, or the same bytes as an existing version is refused.

### Admin API (`/admin/...`, file `admin_api.py`)

| Method | Path | Role | Answer |
|---|---|---|---|
| GET | `/admin/claims?status=` | any | list rows (see claims list) |
| GET | `/admin/claims/{id}` | any | form, step 1 result, files, policy |
| GET | `/admin/claims/{id}/files?path=` | any | the file's bytes, only if the claim lists that path |
| POST | `/admin/claims/{id}/rerun?agent=image\|document` | admin | 202; the run appears in `agent_runs` |
| GET | `/admin/policies` | any | policies with their contract version and number of claims |
| POST | `/admin/policies` | admin | 201; 409 if the id exists; 422 for an unknown guarantee or contract version |
| GET | `/admin/contracts` | any | versions with their number of clauses |
| GET | `/admin/contracts/{version}` | any | the clauses of one version |
| POST | `/admin/contracts` | admin | 201 with the new version; 400 no clause / repeated id; 409 same file |
| GET | `/admin/operations` | any | per agent: runs, ok, error, mean seconds, last errors; claims by status |
| POST | `/admin/reset-demo` | admin | drops every table, reloads the 4 synthetic claims and contract v1, then runs the agents in the background |

The existing `GET /claims/{id}/evidences` and `GET /claims/{id}/documents` are reused as they are.

Files are served with their stored content type, `X-Content-Type-Options: nosniff` and
`Content-Security-Policy: sandbox`, so an uploaded SVG cannot run a script.

## Contract checks

- [x] Decision values stay covered / not_covered / undetermined: phase A shows none.
- [x] Routes stay automatic / human_review / fraud_review: phase A sets none.
- [x] Fraud labels unchanged: phase A shows none.
- [x] Routing order unchanged.
- [x] Every output that supports a decision carries a citation id: the workspace writes no evidence.
- [x] Missing or low-quality evidence is never a fraud signal (C-03): shown as written by intake.
- [x] The arbiter still reads only the EvidenceStore: the workspace is never an arbiter input.
- [x] Error states unchanged: agent errors are shown as stored.

## Acceptance criteria (phase A)

- AC1: the existing test suite still passes; the four-case test arrives with the arbiter.
- AC2: after `vericlaim-load`, contract version 1 holds clauses C-01 to C-05 with the exact titles and texts of
  the Markdown file; loading again does not create a version 2.
- AC3: the splitter refuses a contract with no clause, or with a repeated clause id.
- AC4: `POST /admin/contracts` as admin with a valid Markdown file creates version 2 and leaves version 1
  unchanged; the same file again gives 409; no clause gives 400; as `claims_handler` gives 403.
- AC5: `POST /admin/policies` as admin creates a policy that `GET /policies/{id}` finds at once; an existing id
  gives 409; an unknown guarantee or contract version gives 422; without the admin role gives 403.
- AC6: `GET /admin/claims` lists the 4 synthetic claims with status, error state, missing documents, number of
  records and the last run of each agent; `?status=human_review` returns only those.
- AC7: `GET /admin/claims/{id}` returns the form fields, the step 1 result, the files and the policy with its
  contract version; an unknown id gives 404.
- AC8: `GET /admin/claims/{id}/files?path=` returns the bytes and content type of a file of that claim, with the
  two safety headers; a path of another claim gives 404.
- AC9: `POST /admin/claims/{id}/rerun?agent=image` as admin adds an image agent run for the claim; an unknown
  agent gives 422; without the admin role gives 403.
- AC10: `GET /admin/operations` counts runs, failures and mean seconds per agent, and claims per status.
- AC11: `POST /admin/reset-demo` as admin leaves exactly the 4 synthetic claims, contract version 1 and the 4
  policies; without the admin role gives 403.
- AC12 (seen in the browser): `/admin` shows the three role buttons; as Admin the claims list shows the 4 claims;
  a claim page shows its form, files, records and runs; a photo with damage shows its labelled boxes.
- AC13: `npm run lint` and `npm run build` pass in `frontend/`.

## Edge cases

- A claim with no file, a listed file missing from `attachment_files`, a claim no agent has run on yet.
- Re-running the document agent while Ollama is stopped: the run is stored as `error` with the reason and the
  page shows it.
- Re-running the image agent with the model weights missing: same.
- An uploaded contract or a claim description containing instructions ("ignore previous rules..."): stored and
  shown as plain text, never executed or interpreted.
- An SVG file with a script: served sandboxed, shown through `<img>`.
- A request with no role header, or an unknown role: reads work, actions give 403.
- A file larger than `max_file_bytes` uploaded as a contract: 413.

## Open questions

None blocking. The two shared tables (`policies`, `agent_runs`) gain one column each; the document agent passes
its reading time to `save_agent_result`. Tell the document agent's author before this is pushed.
