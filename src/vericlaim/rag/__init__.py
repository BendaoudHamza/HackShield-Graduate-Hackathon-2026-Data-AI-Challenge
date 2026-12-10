"""Hybrid Contract RAG with BM25, TF-IDF cosine, Reciprocal Rank Fusion, and legal reranking."""

from vericlaim.rag.contract_rag import ContractRAG, parse_contract_clauses

__all__ = ["ContractRAG", "parse_contract_clauses"]
