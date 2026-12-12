# Plan: 002 Admin workspace, phase A

## Summary

A FastAPI router under `/admin` reads what steps 1 and 2 already store, plus two new tables for the general
conditions, and lets the Admin role add a policy, upload a contract version, re-run an agent and reset the demo.
A new section of the Next.js app, `/admin`, shows it. No model, no LLM and no decision logic are added.

## Modules touched

| File | Change |
|---|---|
| `backend/src/vericlaim/clauses.py` (new) | split a Markdown contract into clauses; store a version; load version 1 once |
| `backend/src/vericlaim/admin_api.py` (new) | the `/admin` router: role check, reads, actions |
| `backend/src/vericlaim/db.py` | `ContractVersionRow`, `ClauseRow`; `policies.contract_version`, `agent_runs.seconds` |
| `backend/src/vericlaim/evidence_store.py` | `save_agent_result(..., seconds=None)` |
| `backend/src/vericlaim/analyse.py` | times the image agent |
| `backend/src/vericlaim/documents.py` | passes the reading time to `save_agent_result` (one argument) |
| `backend/src/vericlaim/store.py` | `load_dataset` also loads contract version 1 |
| `backend/src/vericlaim/api.py` | includes the router; loads contract version 1 at start if missing |
| `frontend/src/admin/*` (new), `frontend/src/app/admin/*` (new) | the workspace pages |

`clauses.py` is a new module because the plan's `policy_rag.py` is for retrieval (phase B); reading and storing
the contract is needed before any retrieval and by the citation validator.

## Data contract

- No change to `Evidence`, `DecisionRecord`, routes, decisions or fraud labels.
- New tables `contract_versions(version, title, source_name, sha256, created_at)` and
  `clauses(version, clause_id, title, text, position)`.
- `policies.contract_version integer not null default 1`, `agent_runs.seconds double precision null`, added with
  `alter table ... add column if not exists` for databases created before.
- Pydantic answers in `admin_api.py`: `AdminClaimRow`, `AdminClaim`, `AdminFile`, `AdminPolicy`, `NewPolicy`,
  `ContractVersionOut`, `ClauseOut`, `AgentFigures`, `Operations`.

## Models and tools

None new. Re-running uses the image agent (damage + parts models, Mac GPU) and the document agent (NuExtract3 in
Ollama) exactly as the command-line tools do.

## Flow

1. `vericlaim-load` (and the API at start) loads `contracts/auto-policy-synthetic.md` as version 1 unless a version
   with the same SHA-256 exists.
2. The browser sends `X-VeriClaim-Role` with every request; actions check it is `admin`.
3. Reads join `claims`, `attachment_files`, `evidences`, `agent_runs`, `policies`, `clauses`.
4. Re-run and reset answer at once (202) and run the agents in a FastAPI background task, each with its own
   database session; the result is a new row in `agent_runs`.
5. Upload: size limit, UTF-8, same-bytes check (409), split (400 on no clause or a repeated id), store as
   `max(version) + 1`.

## Failure handling

| Failure | What happens |
|---|---|
| Ollama stopped or weights missing during a re-run | the agent stores an `error` run with the reason, as on the command line |
| A listed file missing from `attachment_files` | listed with `stored = false`; no preview |
| Unknown claim, version or path | 404 |
| Bad upload (not text, no clause, repeated id) | 400 with the reason; nothing stored |

## Tests

- `tests/test_clauses.py`: splitting (titles, texts, order), refusals, version 1 loaded once.
- `tests/test_admin_api.py` (Postgres): every route of the table in the spec, including 403, 404, 409 and 422
  answers; re-run with the fake detector; reset with the agents replaced by a recorder.
- Perturbation (plan section 9): an unreadable file stays visible with its quality note on the claim page.
- Frontend: `npm run lint`, `npm run build`, and screenshots of the pages against a running API.

## Gate

- Orchestrator stays code; no LLM chooses a step or a route: yes, no LLM is added.
- Agents read only their own files and write only `ev-<their source>-*`: yes, unchanged.
- The arbiter input type stays `EvidenceStore`: yes, no arbiter change.
- Every decision path ends with a non-empty, validated `citations` list: not affected (no decision in phase A).
- No secret, key, real personal data or model weight is committed: yes.
- Works with local models: yes, no new model.

## Risks

- Reset drops every table, including claims sent from the portal. The button asks for confirmation and says so.
- No authentication: anyone who can reach the API can act as Admin. Local demo only; written in the README.
- Next.js 16 differs from older versions: read `node_modules/next/dist/docs/` before writing the pages.
