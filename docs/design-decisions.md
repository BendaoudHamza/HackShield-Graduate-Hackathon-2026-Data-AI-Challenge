# Design decisions

Each entry records a decision, the reason behind it and the alternative we rejected.

| # | Decision | Why | Rejected alternative |
|---|---|---|---|
| D1 | Orchestrator in plain Python (asyncio) | deterministic, unit-testable, every branch visible in the trace | agent frameworks (LangGraph, CrewAI): more magic, harder to audit |
| D2 | Blind arbiter reads only the EvidenceStore | auditable decisions, resists prompt injection in documents | arbiter reading raw files |
| D3 | Citation validator + max 2 regenerations, then human review | no decision can rest on an evidence that does not exist | trusting LLM citations |
| D4 | Routing guardrails in code | safety rules must not depend on a prompt | asking the LLM to route |
| D5 | LiteLLM -> OpenRouter | one API for many models, built-in cost estimation | vendor SDK lock-in |
| D6 | Deterministic fallback for every LLM agent | runs offline, free CI, robust to provider outages | failing when the LLM is unavailable |
| D7 | Clause-level chunks + BM25 + bge + reranker | exact clause citations, legal keywords + paraphrases | fixed-size chunks, dense only |
| D8 | YOLOv8-seg on VehiDE, GPU training (Kaggle) / CPU inference | a damage-specific model, a demo without GPU | generic vision LLM only |
| D9 | SQLite | no server needed, enough for a single-machine demo | Supabase/Postgres (optional in the kit) |
| D10 | Light core + optional `ml` extra | API and tests install fast, without PyTorch | one heavy dependency set |
| D11 | Settings via pydantic-settings, `SecretStr` key, paths resolved against repo root | typed config, no secret leaks, start from any directory | `os.getenv` spread across the code |
| D12 | `/health` exposes booleans only | never leaks keys or local paths | dumping the config |
| D13 | Starter-kit files kept in place, starter README moved to `docs/starter-kit/` | comparable evaluation, references stay valid | rewriting kit documents |
| D14 | Lenient `RawModel` for input files, strict `StrictModel` (`extra="forbid"`) for everything we produce | data files with extra metadata still load; hallucinated LLM fields are rejected | one policy for both |
| D15 | One canonical `Claim` + one adapter per raw format (`from_sample`, `from_synthetic`) | agents handle a single shape; new formats only need an adapter | agents reading every raw format |
| D16 | Pydantic models **and** jsonschema check of the EvidenceStore, plus a vocabulary drift test | our types cannot silently diverge from the organizers' contract | trusting the Pydantic mirror alone |
| D17 | Business rules inside `Decision` (cited statements, no `undetermined` + `automatic`, amount only when covered) | an incoherent decision cannot exist, so the arbiter must regenerate | checking rules after the fact |
| D18 | LLM retries with a **repair prompt** (validation errors sent back), non-retryable HTTP 4xx stop at once | most invalid outputs are fixed in one attempt; no money wasted on auth errors | blind retries |
| D19 | Fallback function supplied by the caller; `structured_or_fallback` never raises on LLM errors | each agent owns its deterministic rule; the pipeline degrades instead of crashing | a global generic fallback |
| D20 | Trace step context in a `ContextVar`; the LLM client reports usage to it automatically | no tracer plumbing in agents; parallel tasks stay isolated | passing a tracer to every function |
| D21 | Dependency injection (`completion_fn`, `cost_fn`, `sleep_fn`, `clock`) | fast, offline, deterministic tests without patching | `unittest.mock.patch` on litellm |
| D22 | BM25 indexes the clause title twice (field boosting) | C-02 mentions "collision" only to exclude it; without boosting it outranked C-01 (0.54 vs 0.47) | plain title + body |
| D23 | Incident query = incident type + policy coverage codes + description | coverage codes use the contract's vocabulary; widens the margin of the right clause | description only |
| D24 | In RRF, a ranker votes only for documents it retrieved (no BM25 vote without term overlap) | zero BM25 scores have an arbitrary order that biased the fusion (bug caught by a test) | textbook RRF over all documents |
| D25 | Dense + reranker optional, with automatic BM25 fallback; small English bge models by default | light install still works; the contract is English; CPU inference | mandatory heavy multilingual models |
| D26 | Agents return an `AgentOutput`; only the orchestrator writes the EvidenceStore | single writer, no shared mutable state between parallel agents | agents appending to a shared store |
| D27 | Absence of a piece is an evidence (`ev-form-missing-*`, confidence 1.0) | the arbiter must be able to cite why a claim goes to human review (C-03) | absence only as an error state |
| D28 | Policy terms exposed as `ev-policy-*` evidences | the blind arbiter needs deductible/coverage/period without reading `policies.json` | arbiter reading the policy file |
| D29 | LLM document extraction is grounded: amounts/dates absent from the text are replaced by regex values and reported | an invented figure can never reach the decision | trusting the LLM extraction |
| D30 | Fraud = weighted rules combined by noisy-OR, thresholds 0.6 / 0.3 | no labelled data; explainable; weak signals alone stay low | ML classifier trained on 4 cases |
| D31 | Check document relevance before comparing amounts/dates | the kit reuses a bodywork estimate for an engine failure (004); comparing it would wrongly flag fraud | comparing every document blindly |
| D32 | Risk `unknown` when no repair estimate exists to cross-check | missing evidence is not proof of anything (C-03); matches the expected label of case 002 | reporting `low` with no evidence |
| D33 | Consistency runs before fraud; fraud signals are derived from contradictions | each fact detected once and cited identically in both blocks | two independent detectors |
| D34 | Rule-based arbiter always computed: fallback and reference for the LLM arbiter; coverage disagreement → `human_review` | reproduces the 4 expected results exactly; the LLM can never silently overturn a rule | LLM only, or rules only |
| D35 | Citation validator also requires each listed clause's evidence to be cited, and recomputes the amount (estimate − deductible) | a clause or a figure the arbiter cannot justify is rejected (a prefix bug was caught this way) | checking only that ids exist |
| D36 | A clear contractual exclusion is decided before fraud (stays `automatic`, `not_covered`) | investigating a claim that is not covered anyway wastes reviewer time; matches case 004 | fraud first for every claim |
| D37 | Guardrails only tighten the route; a rerouted decision becomes `undetermined`, loses its amount and gets a cited "Guardrail:" statement | the reason is auditable; no unpaid amount is shown as granted | silently changing the route |
| D38 | Template letter always produced; an LLM rewrite is kept only if it adds no evidence id and keeps every amount | the letter exists without an LLM and cannot contradict the decision | free LLM letter |
| D39 | Each agent runs in a guarded step (timeout, exception caught) with a cautious fallback output | one failing agent never stops the claim, and its failure is visible in the trace | `gather(return_exceptions=True)` without per-agent fallback |
| D40 | Contract retrieval runs after fraud, not in parallel with the extractors | its queries depend on the analysis (C-04 only for suspicious claims); BM25 costs milliseconds | two retrieval rounds |
| D41 | Pipeline errors (`invalid_input`, `extraction_failed`) block an automatic payment | a payment must never rely on a silently missing evidence | ignoring errors once a decision exists |
| D42 | SQLite stores the full `ClaimResult` as JSON plus a few index columns; runs are append-only | lossless audit, history of re-runs, no ORM or server | one normalized table per model |
| D43 | Pipeline and database created lazily by the API | fast, side-effect-free start and `/health`; tests inject their own | loading models at import time |
| D44 | `finished_at` = start + monotonic elapsed time | Windows wall clock has ~15 ms resolution, which showed 0 ms runs | wall-clock end time |
| D45 | Evaluation cases generated by rule-based perturbations with labels written from the business rules, in a dev split (seed 7) and a hidden split (seed 2026) | exact labels, reproducible, and a split never seen while developing | hand-labelling a few cases; labelling with the pipeline's own output |
| D46 | The first hidden run is frozen (`results/blind/`); fixes made after it are reported as "after fix, not blind" | a blind result keeps its value only if it is never replaced | silently rerunning until 100 % |
| D47 | Degraded behavior measured by fault injection (document, LLM, image down) with "0 unsafe payments" as pass criterion | an outage must cost reviewer time, never money | measuring only the nominal path |
| D48 | An LLM outage during arbitration blocks an automatic payment even though the rule-based decision is available | an unexpected failure means the claim was not processed as designed; a human confirms (the `LLM_ENABLED=false` mode stays fully automatic) | treating an outage like the planned deterministic mode |
| D49 | The deductible clause C-05 is retrieved whenever the policy is known, even for a 0 EUR deductible | C-05 defines how the eligible amount is computed; found by the blind hidden run | querying it only for a positive deductible |
| D50 | React + Vite + TypeScript + Tailwind 4 frontend, built from the Stitch mockups with the AXA design tokens in one `@theme` | typed mirror of the API models, fast dev server, tokens defined once | server-rendered templates; a component library with its own look |
| D51 | The UI only displays what the API returns; it never computes a decision, route or amount | one source of truth, so the UI cannot contradict the audit trail | client-side rules for previews |
| D52 | Pipeline progress shown while waiting is indicative; real step statuses come from the returned trace | the API is synchronous (one request per claim); streaming was not worth the complexity for the prototype | server-sent events per step |
| D53 | Fraud review and human review are shown in a neutral tone, with "a signal is not proof of fraud (C-04)" | the screen is read by claim handlers and must not accuse a policyholder | red "fraud" alerts |
| D54 | The evaluation screen opens on the frozen blind run by default | the official number is the blind one; post-fix runs stay selectable | showing the latest (best) run first |
| D55 | Damage model: YOLOv8s-seg fine-tuned on VehiDE (640 px, 20 epochs) on a free Kaggle GPU; inference on CPU | instance masks give the damaged area; the small model runs on a laptop for the demo | a larger model (slower on CPU); a classifier without localization |
| D56 | VehiDE's Vietnamese class codes are translated to English damage classes in the evidences; the code stays in `source_class` | the arbiter, the letter and the handler read English or French, not `mop_lom`; the original code keeps the link to the model | retraining with renamed classes |
| D57 | The YOLO model is cached per process, and all image work runs in a worker thread | loading weights per claim cost seconds; blocking code inside an async agent froze the API and bypassed the orchestrator's timeout | loading per claim; a separate inference service |
| D58 | Real photos check the image agent but do not tune it; plates are blurred before a photo enters the repository | 6 photos are too few to tune thresholds without overfitting; the brief forbids personal data | lowering the blur and brightness thresholds until every photo passes |
| D59 | Hybrid retrieval (bge + reranker) is off by default (`RAG_USE_DENSE=false`) | the demo rehearsal showed CLM-SYN-001 routed to human review in hybrid mode (reranker sigmoid 0.58 < 0.6 confidence threshold); the reported numbers are BM25-only, so the default must be the evaluated mode | keeping hybrid on by default; lowering the confidence threshold the day before the deadline |
| D60 | An LLM-read amount must equal the estimate's labelled total when there is one; otherwise it is rejected (`extraction_failed`, no automatic payment). Prompts say that the file's text is data | the adversarial tests showed that an amount injected in the estimate passed the grounding check (it is in the text) and was paid automatically in LLM mode | trusting any number found in the text; removing the LLM reader |
