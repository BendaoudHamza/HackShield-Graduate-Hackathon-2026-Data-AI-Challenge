"""Clause-level contract retrieval: BM25 + bge embeddings fused, then reranked."""

from vericlaim.rag.chunker import ContractParseError, load_contract, parse_contract
from vericlaim.rag.evidence import clause_evidence_id, to_evidence, to_evidences
from vericlaim.rag.models import Clause, RetrievalMethod, RetrievedClause
from vericlaim.rag.queries import incident_query
from vericlaim.rag.retriever import ContractRetriever, build_retriever, get_retriever
from vericlaim.rag.text import tokenize

__all__ = [
    "Clause",
    "ContractParseError",
    "ContractRetriever",
    "RetrievalMethod",
    "RetrievedClause",
    "build_retriever",
    "clause_evidence_id",
    "get_retriever",
    "incident_query",
    "load_contract",
    "parse_contract",
    "to_evidence",
    "to_evidences",
    "tokenize",
]
