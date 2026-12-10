# vericlaim.rag

> Status: implemented and tested (`tests/test_rag.py`). BM25 mode is tested on the real contract. Hybrid and rerank modes are tested with fakes, plus an opt-in test with the real bge models.

## Purpose

Retrieve the contract clauses (C-01…C-05) that apply to a claim and turn them into `contract` evidences, so that the blind arbiter can cite the contract wording.

## Inputs/Outputs

- **Inputs**: the contract (`CONTRACT_PATH`) and a text query, for example `incident_query(claim)` or a query built from another agent's finding.
- **Outputs**: `RetrievedClause` hits (`clause`, `score`, `confidence`, `method`, `bm25_rank`, `dense_rank`, `rerank_score`), then `Evidence` objects via `to_evidences()`.

| File | Content |
|---|---|
| `chunker.py` | `load_contract()`, `parse_contract()`, `ContractParseError`: one clause = one chunk |
| `text.py` | `tokenize()`: normalization, stopwords, light stemming for BM25 |
| `dense.py` | optional bge encoder and cross-encoder reranker (`ml` extra); `Encoder`/`Reranker` protocols |
| `retriever.py` | `ContractRetriever` (BM25 → RRF fusion → rerank), `build_retriever()`, `get_retriever()` (cached) |
| `queries.py` | `incident_query(claim)`: incident type + policy coverage codes + description |
| `evidence.py` | `to_evidence()`, `to_evidences()`: hits become `ev-contract-c-XX` evidences |
| `models.py` | `Clause`, `RetrievedClause` |

## How it works

```python
retriever = get_retriever()                                   # built once per process
hits = retriever.retrieve(incident_query(claim), top_k=3)     # CLM-SYN-004 -> C-02 first
evidences = to_evidences(hits)                                # ev-contract-c-02, ...
```

1. **Chunking**: each `## Clause C-XX - Title` heading starts a clause that runs to the next level-2 heading. Inline code backticks are removed. Each clause gets `source_ref = <file>#C-XX`.
2. **BM25** (`rank-bm25`):
   - Tokens are lowercased, accent-free and split on non-alphanumerics, so `collision_damage` gives `collision` + `damage`.
   - French and English stopwords are removed, and a light stemmer makes `covered`/`cover` and `estimated`/`estimate` match.
   - The clause **title is indexed twice** (field boosting).
3. **Dense** (if available): `BAAI/bge-small-en-v1.5` embeddings, with the bge query instruction. Similarity is the cosine.
4. **Reciprocal Rank Fusion**: `score = 1/(60 + bm25_rank) + 1/(60 + dense_rank)`. A clause sharing no term with the query gets **no BM25 vote**.
5. **Rerank** (if available): `BAAI/bge-reranker-base` re-scores the top `2 × top_k` fused candidates.
6. **Confidence** in [0, 1]:
   - with a reranker: the sigmoid of its score;
   - otherwise `0.5 + 0.45 × score / best score`, so the best hit gets 0.95.
7. **BM25-only mode** (no `ml` extra, or `RAG_USE_DENSE=false`): clauses with no shared term are dropped, so an unrelated query returns `[]`.

Measured on the real cases (BM25 mode, `incident_query`):

| Case | Top hit | Top-2 BM25 scores |
|---|---|---|
| CLM-SYN-001 / 002 (collision) | C-01 | 1.50 vs 1.31 (C-02) |
| CLM-SYN-003 (collision) | C-01 | 3.28 vs 1.56 (C-02) |
| CLM-SYN-004 (engine failure) | C-02 | 6.44 vs 0.55 (C-01) |

Queries built from findings: "missing repair estimate…" → C-03, "contradiction between the declared date and the repair estimate" → C-04, "deductible subtracted…" → C-05.

## Design choices

- **Clause-level chunks**: a citation always points to one complete clause with its official id. The contract is short, so there is no reason to cut it into arbitrary windows.
- **Title boosting**: C-02's body mentions "collision" only to *exclude* it. Without boosting, BM25 ranked C-02 above C-01 for plain collisions (measured 0.54 vs 0.47).
- **Coverage codes in the query**: they carry the contract's vocabulary (`collision_damage`), which widens the margin of the right clause.
- **RRF votes only for retrieved documents**: otherwise BM25's arbitrary order among zero scores would bias the fusion. A test caught this bug.
- **Dense and rerank are optional**: the light install stays fully functional. The `Encoder`/`Reranker` protocols allow injecting fakes in tests.
- **Small English default models**: the contract is in English and inference runs on CPU. Both models can be changed in `.env` (see [docs/configuration.md](../../../docs/configuration.md)).

## Error handling

- A missing, empty or malformed contract, or one with duplicated ids, raises `ContractParseError` with an explicit message (file name only, no full path).
- Dense model loading failures (extra missing, download error) are logged, and the retriever **falls back to BM25**.
- An empty or stopword-only query returns `[]`. The contract agent then reports missing contract evidence, which leads to `human_review`.

## How to run/test

```powershell
cd backend
pytest tests/test_rag.py -v
# real bge models (needs: pip install -e ".[ml]"; downloads ~1.2 GB on first run)
$env:VERICLAIM_LIVE_ML = "1"; pytest tests/test_rag.py -m live -v; Remove-Item Env:VERICLAIM_LIVE_ML
python -c "from vericlaim.rag import get_retriever as g; r=g(); print(r.method, [(h.clause.clause_id, h.confidence) for h in r.retrieve('engine failure without collision')])"
```

## Limitations

- **Small BM25 margins** on plain collisions (1.50 vs 1.31). The contract agent therefore runs several targeted queries, and the arbiter reads the clause text. Dense retrieval and reranking widen the margin.
- **Cross-language gap in BM25 mode**: French claims (such as the sample "Choc latéral…") barely match the English contract. Hybrid mode solves this only with a multilingual model (for example `BAAI/bge-m3` + `BAAI/bge-reranker-v2-m3`, which are larger).
- **BM25 ignores negation** ("without an insured collision"). The reranker understands it.
- The parser expects the `## Clause C-XX - Title` format of the kit's contract.
