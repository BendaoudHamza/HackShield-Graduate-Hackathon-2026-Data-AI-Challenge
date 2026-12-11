# Tasks: 005 Policy RAG (clause retrieval for the arbiter)

The task list as it was given (written as `specs/003-policy-rag/tasks.md`), with what was done. Where the code
differs from a task, the line says why. Paths are under `backend/`.

### Setup and contracts

- [x] T000 `spec.md` and `plan.md` written; plan gate passed. Number 005: 003 is the decision spec.
- [x] T001 `Clause`, `PolicyQuery`, `ClauseHit`, `ConditionCheck` in `src/vericlaim/models.py`. `Clause` has
      `guarantees` and `excludes` (tuples) instead of one `guarantee`: C-02 belongs to `collision_damage` and
      excludes `mechanical_failure`, and a real contract names several guarantees in one clause.
- [x] T002 `src/vericlaim/policy_rag.yaml` (next to the module: there is no `config/` folder). The guarantee map is a
      list of words per guarantee, read from the clause text, not a map by clause id, so a new contract version is
      tagged from its own words. Threshold 0.50, calibrated (see verify.md).

### Clause loading

- [x] T003 `test_load_clauses`, `test_tags_come_from_the_words_not_the_clause_ids`.
- [x] T004 `load_clauses(path)`, `tag_clause`, reusing `clauses.parse_contract`. The pipeline reads the clauses of the
      policy's contract version from the `clauses` table (`policy_clauses`).

### Query building

- [x] T005 `test_build_queries_per_case` (4 cases), `test_004_asks_no_contradiction_although_signals_fired`.
- [x] T006 `build_queries`. The questions follow the routing order: a claim settled by its dates or an exclusion is
      only asked `dates` and `cover_exclusion`. Without this, CLM-SYN-004 (two review signals) would be asked the
      contradictions question, against the acceptance table. `{manoeuvre}` and `{impact_object}` were left out of
      the `cover_exclusion` template: no record holds them, and `ev-form-story-*` does not exist.
- [x] T007 `test_query_ignores_injection`, `test_values_that_are_not_clean_words_never_reach_a_question`.

### Retrieval v1

- [x] T008 `test_retrieval_expected_clauses`, `test_every_clause_the_arbiter_cites_was_found`,
      `test_each_question_finds_only_its_clause`.
- [x] T009 `retrieve`. Not `rank_bm25`: its scores have no fixed scale on five clauses, and "What is the weather on
      Mars?" scored 0.61 on C-01, so no threshold could say "no clause". The score is the share of the question's
      word weight found in the clause (0 to 1). Coverage filter changed: the claim's own guarantee is kept even when
      it was not bought (the dev set's rule 3 cases cite C-01 for it), and the policy's other guarantees are left
      out; each hit says `in_policy`.
- [x] T010 `test_exclusion_always_included`.

### Evidence records and citations

- [x] T011 `test_hits_become_evidence`. Ids use `-`: `ev-contract-cover-exclusion-c-02` (the id pattern refuses `_`).
- [x] T012 `hits_to_evidence`.
- [x] T013 `test_no_clause_found`. The `-none` record holds `error_state: needs_human_review`; the arbiter's rule 6
      sends a claim that would be paid to a person.

### Condition check (prompt P3)

- [x] T014 `test_condition_check_c01_case001` (fake LLM).
- [x] T015 `check_conditions` through Ollama's `/api/chat` with a JSON schema (`OllamaConditionModel`), not LiteLLM:
      the project already calls Ollama with httpx. Model `VERICLAIM_LLM_MODEL` (default `qwen3.5:4b`), off unless
      `VERICLAIM_CHECK_CONDITIONS=true`. The answer has one clause-level verdict (`clause_applies`), the only one
      the arbiter reads: the real model names the single conditions itself, so their true or false has no fixed
      meaning (measured, see verify.md).
- [x] T016 `test_condition_unknown_not_false`.

### Retrieval v2: dense + rerank

- [x] T017 [P] `bge-m3` dense search (Ollama `/api/embed`, `rag_readers.OllamaEmbedder`) merged with the keyword
      ranking by RRF (k = 60), behind `retrieval: keywords | hybrid` in `policy_rag.yaml` (`keywords` is the v1
      score; plain BM25 was dropped, see T009) or `VERICLAIM_RAG_RETRIEVAL`. T008 and T010 pass with `hybrid`, with a
      fake reader that ranks everything backwards too, and with the real bge-m3 (`test_real_readers_keep_the_exact_clauses`).
      The neural readers read the question without its numbers and dates (`semantic_templates`): with
      "1846.97 EUR" in it the reranker gives the deductible clause 0.01 instead of 0.45.
- [x] T018 [P] `bge-reranker-v2-m3` with `transformers` (extra `rerank`, `rag_readers.TransformersReranker`), on the
      best 10 candidates. A clause is found when one reader reaches its own threshold; a failing reader is left out
      and named, the keywords go on. `rerank_threshold: 0.35`, calibrated on `data/mock-dataset/dev` only
      (`python -m vericlaim.rag_eval`, refuses holdout); `dense_threshold` stays above 1 (bge-m3 orders but finds
      nothing alone: no threshold separates its right and wrong clauses). Dev recall in verify.md. The task said
      `data/generated/dev/`: that folder does not exist, the dev set is `data/mock-dataset/dev`.
- [x] T019 [P] AXA "Mon Auto" general conditions (104 pages, September 2026) in `data/raw/long-contract/` (ignored by
      git), cut into 328 windows of its 51 numbered sections by `python -m vericlaim.long_contract`; 5 hand-written
      questions in French and English with their right sections fixed before any search
      (`long-contract-queries.yaml`); recall@3 per reader in verify.md. AXA, not Matmut: the Matmut site timed out.

### Integration

- [x] T020 `orchestrator.decide_claim` runs the search after the agents and before the arbiter; the arbiter still
      receives only the EvidenceStore. A failing search writes `ev-contract-search-failed`, so a payment waits for a
      person (fail closed).
- [x] T021 `test_perturbation_mechanical_failure_finds_c02_and_is_not_covered`, through Postgres (there is no
      `scripts/make_perturbations.py`; the dev set already holds five mechanical-failure perturbations).
- [x] T022 `tracing.trace_policy_search`: one Langfuse trace per claim (its id made from the claim id, session id =
      claim id), a `policy_rag` observation and one child per question with its text, the records it was filled
      from, every clause found with each reader's score, the condition answers, and a WARNING when no clause was
      found. Extra `tracing` (Langfuse SDK 5); off unless `VERICLAIM_LANGFUSE_PUBLIC_KEY`, `_SECRET_KEY` and `_HOST`
      are all set, so no claim leaves the machine by default; a failing trace never stops a decision. Checked with an
      in-memory exporter (tests) and an HTTP capture of the real export; not against a running Langfuse server.

### Close

- [x] T023 `pytest tests/test_four_cases.py`: 4/4, with keywords and with `VERICLAIM_RAG_RETRIEVAL=hybrid
      VERICLAIM_RAG_RERANK=true`.
- [x] T024 verify.md, updated with retrieval v2, the long contract, Langfuse and the full dev run.
