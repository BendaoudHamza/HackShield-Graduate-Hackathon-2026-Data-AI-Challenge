"""Task 05: contract RAG and coverage rules.

* ``clauses``: split the contract into whole clauses with their exact text;
* ``retrieval``: hybrid BM25 + bge-small retrieval in memory, fused by RRF;
* ``coverage``: deterministic coverage rules reading only the EvidenceStore;
* ``analysis``: rules + retrieval -> ``CoverageResult`` and ``ev-contract-c-0x`` evidences.

Evaluate on the synthetic cases: ``python -m vericlaim.contract``.
"""

from vericlaim.contract.analysis import (
    ContractAnalysis,
    ContractAnalysisError,
    ContractAnalyzer,
    QueryResult,
    build_queries,
    clause_evidence,
)
from vericlaim.contract.clauses import Clause, ContractFileError, ContractIndex, load_contract, parse_contract
from vericlaim.contract.coverage import ClauseBasis, CoverageAssessment, assess, assess_coverage
from vericlaim.contract.retrieval import ClauseHit, HybridRetriever, build_retriever, load_embedder, tokenize

__all__ = [
    "Clause",
    "ClauseBasis",
    "ClauseHit",
    "ContractAnalysis",
    "ContractAnalysisError",
    "ContractAnalyzer",
    "ContractFileError",
    "ContractIndex",
    "CoverageAssessment",
    "HybridRetriever",
    "QueryResult",
    "assess",
    "assess_coverage",
    "build_queries",
    "build_retriever",
    "clause_evidence",
    "load_contract",
    "load_embedder",
    "parse_contract",
    "tokenize",
]
