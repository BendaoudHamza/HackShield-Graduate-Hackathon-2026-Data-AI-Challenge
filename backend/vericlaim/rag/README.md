# vericlaim.rag

> Status: skeleton (to be implemented).

## Purpose

Retrieve the contract clauses (C-01, C-02…) that apply to a claim, so that the contract agent and the arbiter can cite them.

## Inputs/Outputs

- **Input**: a query built from the claim facts, plus the contract (`CONTRACT_PATH`).
- **Output**: ranked clauses `(clause_id, text, score)` that become `contract` evidences.

## How it works

1. **Clause-level chunking**: one chunk = one clause, identified by its id. No arbitrary windows.
2. **Hybrid retrieval**: BM25 (`rank-bm25`) + dense `bge` embeddings, fused with Reciprocal Rank Fusion.
3. **Reranking** of the top candidates with a cross-encoder (bge reranker).

## Design choices

- Clause chunks let citations point to exact contract ids and avoid half-clauses.
- BM25 handles exact legal terms ("franchise", "exclusion"). Embeddings handle paraphrases.
- If the `ml` extra is missing, retrieval falls back to **BM25 only**.

## Error handling

A missing or unparsable contract raises a configuration error at startup. If no clause passes the threshold, the claim is flagged as missing evidence, which leads to `human_review`.

## How to run/test

`pytest tests/rag` (added with this module).

## Limitations

The contract is small. The models are multilingual but not specialized for French insurance texts.
