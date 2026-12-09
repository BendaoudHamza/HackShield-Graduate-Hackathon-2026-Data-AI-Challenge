# System architecture

The foundation persists one immutable, claim-scoped EvidenceStore snapshot as PostgreSQL JSONB. PostgreSQL also stores contract chunks keyed by contract version and clause, with optional pgvector embeddings. Alembic owns schema changes. Attachments stay outside both tables. Model discovery is explicit so offline integration requires no credentials.

## Processing design

1. Intake assigns claim and opaque asset identifiers. A fixed Python coordinator dispatches independent extractors concurrently with per-stage deadlines. Each specialist receives only its own asset and returns observations or an explicit error.
2. The coordinator binds results to their request, rejects duplicate evidence IDs and assembles a validated store. Adapters supply source locators and typed observations. Prompts and document instructions never select tools or stages.
3. Contract RAG filters to the applicable policy version, retrieves candidate sections with lexical and vector searches, follows references and checks clause identity, quoted text and applicability. Register selected clauses as contract evidence. Embeddings in a search must share a model and dimension.
4. Deterministic rules evaluate effective dates, exclusions, limits and deductible using Decimal EUR. A simulator reruns those same rules on a copied scenario. Cross-modal comparisons and historical similarity create cited risk signals. Missing evidence lowers completeness. Risk and unresolved contradictions route to a reviewer.
5. The blind arbiter accepts a validated snapshot as its only argument. It has no attachment resolver, filesystem tools or retrieval client. Bind every conclusion to evidence from that snapshot. Validate substantive support using rule inputs and contract text before publication. Escalate unsupported conclusions. Decision letters, counterfactuals, graph views and investigation chat consume the approved cited facts.
6. Persist decisions and append reviewer overrides with actor, reason, previous decision and timestamp. Record model, retries, token usage, estimated cost and stage durations separately from sensitive content.

Only snapshot persistence, citation lookup, extraction contracts, provider setup and the initial database schema ship in the foundation. Run tracking, audit, decisions and review become separate migrations as those features land.
