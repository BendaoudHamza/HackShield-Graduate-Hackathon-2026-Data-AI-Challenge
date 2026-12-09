"""Section-aware Hybrid Contract RAG (BM25 + TF-IDF Cosine + RRF)."""

from vericlaim.rag.contract_rag import HybridContractRAG, parse_contract_clauses

__all__ = ["HybridContractRAG", "parse_contract_clauses"]
