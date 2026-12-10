"""Contract analysis for one claim: coverage rules + clause retrieval -> contract evidences.

Input is the EvidenceStore only (blind boundary) plus the contract index, which
is reference data, not a claim file. Output:

* ``CoverageResult`` from the deterministic rules;
* one ``ev-contract-c-0x`` evidence per applicable clause, carrying the exact
  clause text, why it applies (with evidence ids) and where retrieval ranked it;
* the retrieval queries and their ranked hits, for measurement (recall@k).

Rules decide applicability; retrieval never adds or removes a clause. When
retrieval does not surface a clause the rules selected, the clause is still
cited and a ``clause_not_retrieved`` warning is recorded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from vericlaim.config import CONTRACT_TEXT_PATH, Settings, get_settings
from vericlaim.contract.clauses import ContractIndex, load_contract
from vericlaim.contract.coverage import (
    CLAUSE_COLLISION,
    CLAUSE_DEDUCTIBLE,
    CLAUSE_EVIDENCE,
    CLAUSE_MECHANICAL_EXCLUSION,
    CoverageAssessment,
    assess,
)
from vericlaim.contract.retrieval import ClauseHit, HybridRetriever, build_retriever
from vericlaim.models.decision import CoverageResult
from vericlaim.models.evidence import Evidence, EvidenceStore, SourceType

DEFAULT_TOP_K = 3
CLAUSE_CONFIDENCE = 1.0  # exact text copied from the contract file

# Which retrieval query checks which clause.
PURPOSE_COVERAGE = "coverage"
PURPOSE_EVIDENCE = "evidence"
PURPOSE_DEDUCTIBLE = "deductible"
CLAUSE_PURPOSE = {
    CLAUSE_COLLISION: PURPOSE_COVERAGE,
    CLAUSE_MECHANICAL_EXCLUSION: PURPOSE_COVERAGE,
    CLAUSE_EVIDENCE: PURPOSE_EVIDENCE,
    CLAUSE_DEDUCTIBLE: PURPOSE_DEDUCTIBLE,
}


class ContractAnalysisError(ValueError):
    """The store cannot be enriched (e.g. it already holds contract evidences)."""


@dataclass(frozen=True)
class QueryResult:
    purpose: str
    query: str
    hits: tuple[ClauseHit, ...]

    def rank_of(self, clause_id: str) -> int | None:
        return next((h.rank for h in self.hits if h.clause_id == clause_id), None)


@dataclass(frozen=True)
class ContractAnalysis:
    claim_id: str
    coverage: CoverageResult
    evidences: tuple[Evidence, ...]
    queries: tuple[QueryResult, ...]
    retrieval_mode: str  # "hybrid" or "bm25"
    top_k: int
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def retrieval_rank(self, clause_id: str) -> int | None:
        """Rank of ``clause_id`` in the query that checks it (None: not in the top k)."""
        purpose = CLAUSE_PURPOSE.get(clause_id)
        query = next((q for q in self.queries if q.purpose == purpose), None)
        return None if query is None else query.rank_of(clause_id)

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "retrieval_mode": self.retrieval_mode,
            "top_k": self.top_k,
            "coverage": self.coverage.model_dump(mode="json"),
            "contract_evidence_ids": [e.evidence_id for e in self.evidences],
            "queries": [{"purpose": q.purpose, "query": q.query,
                         "hits": [h.__dict__ for h in q.hits]} for q in self.queries],
            "warnings": list(self.warnings),
        }


def _words(value: str) -> str:
    return value.replace("_", " ").replace("-", " ")


def build_queries(store: EvidenceStore, assessment: CoverageAssessment) -> list[tuple[str, str]]:
    """(purpose, query) pairs built from the claim's facts, never from its id."""
    def attribute(evidence_id: str, key: str) -> Any:
        evidence = store.get(evidence_id)
        return None if evidence is None else (evidence.attributes or {}).get(key)

    queries = []
    incident_type = attribute("ev-form-incident-type", "incident_type")
    description = attribute("ev-form-description", "description")
    parts = []
    if incident_type:
        parts.append(f"{_words(str(incident_type))} coverage")
    if description:
        parts.append(str(description))
    if parts:
        queries.append((PURPOSE_COVERAGE, ". ".join(parts)))
    if assessment.evidence_gaps:
        items = sorted({_words(g.split(" ")[0]) for g in assessment.evidence_gaps})
        queries.append((PURPOSE_EVIDENCE, f"missing evidence of the damage: {', '.join(items)}; "
                                          "description and evidence requirement"))
    if assessment.result.deductible_eur is not None:
        queries.append((PURPOSE_DEDUCTIBLE, "deductible subtracted from the eligible repair amount of an "
                                            "accepted covered claim"))
    return queries


def clause_evidence(index: ContractIndex, clause_id: str, applies_because: str,
                    basis_evidence_ids: list[str] | tuple[str, ...] = (),
                    retrieval: dict[str, Any] | None = None) -> Evidence:
    """The ``ev-contract-c-0x`` evidence for one clause, with its exact text.

    Public so later steps (fraud review, C-04) cite clauses the same way.
    Raises ``KeyError`` for a clause that does not exist in the contract.
    """
    clause = index.get(clause_id)
    return Evidence(
        evidence_id=clause.evidence_id, source_type=SourceType.CONTRACT, source_ref=clause.source_ref,
        claim=f"Contract clause {clause.clause_id} ({clause.title}): {clause.text}",
        confidence=CLAUSE_CONFIDENCE,
        attributes={"clause_id": clause.clause_id, "title": clause.title, "text": clause.text,
                    "applies_because": applies_because, "basis_evidence_ids": list(basis_evidence_ids),
                    "retrieval": retrieval},
    )


class ContractAnalyzer:
    """Runs coverage rules and clause retrieval on EvidenceStores."""

    def __init__(self, index: ContractIndex | None = None, retriever: HybridRetriever | None = None, *,
                 top_k: int = DEFAULT_TOP_K):
        self.index = index or (retriever.index if retriever is not None else load_contract())
        self.retriever = retriever or HybridRetriever(self.index)
        self.top_k = top_k

    @classmethod
    def default(cls, settings: Settings | None = None, *, top_k: int = DEFAULT_TOP_K) -> ContractAnalyzer:
        """Real contract + hybrid retriever (BM25 only when the embedding model is unavailable). Cached."""
        settings = settings or get_settings()
        return cls(retriever=_default_retriever(str(CONTRACT_TEXT_PATH), settings.embedding_model), top_k=top_k)

    def analyze(self, store: EvidenceStore) -> ContractAnalysis:
        assessment = assess(store)
        queries = tuple(QueryResult(p, q, tuple(self.retriever.search(q, self.top_k)))
                        for p, q in build_queries(store, assessment))
        by_purpose = {q.purpose: q for q in queries}
        warnings = []
        if self.retriever.mode != "hybrid":
            warnings.append(f"retrieval_bm25_only: {self.retriever.dense_error or 'no embedding model configured'}")
        evidences = []
        for clause_id, basis in assessment.bases.items():
            query = by_purpose.get(CLAUSE_PURPOSE.get(clause_id, ""))
            hit = None if query is None else next((h for h in query.hits if h.clause_id == clause_id), None)
            retrieval = None
            if query is not None:
                retrieval = {"purpose": query.purpose, "query": query.query, "mode": self.retriever.mode,
                             "top_k": self.top_k, "rank": hit.rank if hit else None,
                             "score": hit.score if hit else None}
            if hit is None:
                warnings.append(f"clause_not_retrieved: {clause_id} applies by rule but was not in the top "
                                f"{self.top_k} retrieval results")
            evidences.append(clause_evidence(self.index, clause_id, basis.reason, basis.evidence_ids, retrieval))
        return ContractAnalysis(claim_id=store.claim_id, coverage=assessment.result, evidences=tuple(evidences),
                                queries=queries, retrieval_mode=self.retriever.mode, top_k=self.top_k,
                                warnings=tuple(warnings))

    def apply(self, store: EvidenceStore) -> tuple[EvidenceStore, ContractAnalysis]:
        """A new store with the contract evidences appended (the input store is not modified).

        Fraud and consistency blocks are carried over unchanged.
        """
        existing = sorted(i for i in store.ids() if i.startswith("ev-contract-"))
        if existing:
            raise ContractAnalysisError(f"store {store.claim_id} already holds contract evidences: "
                                        f"{', '.join(existing)}")
        analysis = self.analyze(store)
        data = store.model_dump()
        data["evidences"] = [*data["evidences"], *(e.model_dump() for e in analysis.evidences)]
        return EvidenceStore.model_validate(data), analysis


@lru_cache(maxsize=4)
def _default_retriever(contract_path: str, embedding_model: str | None) -> HybridRetriever:
    return build_retriever(load_contract(Path(contract_path)), embedding_model)
