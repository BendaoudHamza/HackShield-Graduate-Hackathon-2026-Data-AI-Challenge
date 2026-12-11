# Plan: 005 Policy RAG

## Summary

A new step between the agents and the arbiter. Code builds up to five questions from the claim's verified records,
searches the clauses of the policy's contract version, and writes what it finds as `ev-contract-*` records. The
arbiter cites them, and sends a would-be automatic decision to a person when its clause was not found. An optional
local LLM splits each found clause into conditions and answers each one from the records.

## Modules touched

- `backend/src/vericlaim/policy_rag.py` (new): tagging, questions, search, records, condition check.
- `backend/src/vericlaim/policy_rag.yaml` (new): `top_k`, `threshold`, templates, guarantee and incident words.
- `backend/src/vericlaim/models.py`: `Clause`, `PolicyQuery`, `ClauseHit`, `ConditionCheck`.
- `backend/src/vericlaim/orchestrator.py`: `decide_claim` runs the search before the arbiter.
- `backend/src/vericlaim/arbiter.py`: contract records in the citations; the "clause not found" and "condition not
  met" reasons of rule 6.
- `backend/src/vericlaim/config.py`: `check_conditions`, `llm_model`, `llm_timeout_s`.

## Data contract

Records written: `ev-contract-<aspect>-<clause id>` and `ev-contract-<aspect>-none` (see spec). The aspects are
`dates`, `cover_exclusion`, `evidence`, `contradictions` and `amount`. Evidence ids use `-` (the pattern
`^ev-[a-z0-9-]+$` refuses `_`). DecisionRecord: `citations` gains the contract records of the cited clauses; `rule`
6 and `error_state: needs_human_review` when the guard fires.

## Models and tools

- v1 search: keyword match written here, no new dependency. Score = the share of the question's word weight (inverse
  document frequency over the contract's clauses) found in the clause, from 0 to 1. Plain BM25 (`rank_bm25`) was
  measured first: on five clauses its scores have no fixed scale (up to 4.8) and "What is the weather on Mars?"
  scored 0.61 on C-01, so a fixed threshold could never say "no clause".
- Condition check: `qwen3.5:4b` (already pulled in Ollama), called with Ollama's `/api/chat` and a JSON schema, like
  the document agent's client. Changing model is `VERICLAIM_LLM_MODEL`. LiteLLM is not used: the project talks to
  Ollama with httpx already, and it would be a large new dependency for one call.

## Flow

1. `decide_claim` builds the EvidenceStore (agents' records, fraud, consistency).
2. `build_queries` asks `dates` and `cover_exclusion` when the claim has a type and dates. When the claim is not
   settled first by rules 2 or 3 (inside the dates, type not excluded, guarantee bought), it also asks `evidence` when
   a record is missing or unreadable, `contradictions` when a signal fired or the sources disagree, and `amount` when
   the claim may be paid (nothing missing, score below 0.5, not inconsistent). The questions follow the routing order.
3. Candidates: the general clauses, the clauses of the claim's guarantee, the exclusions naming its incident type.
   Clauses of other guarantees are left out. Each hit says whether its guarantee is in the policy (`in_policy`).
4. Each question keeps its `top_k` best clauses at or above `threshold`, else writes `-none`. The exclusions of the
   claim's guarantee and those naming its type are always added to `cover_exclusion` (`reader: rule`).
5. If a condition model is given, each found clause is checked once (prompt P3), and the result goes into its records.
6. The records replace the previous `policy_rag` records of the claim (`save_agent_result`), the store is rebuilt, and
   the arbiter decides.

## Failure handling

- No contract version or no clause: nothing written; the arbiter works as before.
- A question with no clause: `-none` record, `needs_human_review` in its attributes. The arbiter's guard only acts
  on automatic routes.
- LLM down or bad JSON: one retry, then `conditions_error: extraction_failed` on the records; the decision does not
  change (an `unknown` never moves a route).
- Any exception in the search: caught in the orchestrator, logged as an error run; the decision goes on without it.

## Tests

`tests/test_policy_rag.py`: tagging, questions per case, injection, retrieval per case, exclusions at score 0,
records and schema, no clause found, the condition check with a fake LLM, the guard in the arbiter, the
mechanical-failure perturbation through the whole pipeline, and a contract version with other words.
`tests/test_four_cases.py` unchanged and green. A dev-set run with the real models (`vericlaim eval`).

## Risks

- Keyword search is brittle when a new contract uses other words; the threshold is a share of words, not a meaning.
  This is why v2 exists.
- The question rules repeat a little of the routing table (dates, exclusion, missing). A test checks that every
  clause an automatic decision cites was found, so a drift shows up as a failing test.
- A small LLM may answer `false` on a good claim: it can only send the claim to a person, never pay it.

## Gate

- Orchestrator stays code; no LLM chooses a step or a route: yes (the LLM's answer can only add a review reason).
- Agents read only their records and write only `ev-contract-*`: yes.
- The arbiter input type stays `EvidenceStore`: yes.
- Every decision path ends with a non-empty, validated `citations` list: yes, unchanged validator.
- No secret, key or weight committed: yes.
- Local models only, provider change in `.env`: yes (`VERICLAIM_LLM_MODEL`, Ollama URL).
