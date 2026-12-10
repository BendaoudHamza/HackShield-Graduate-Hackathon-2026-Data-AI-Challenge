"""Measure Task 05 on labelled claims: clause selection and retrieval recall@k.

Metrics (labels come from ``expected-results.json``; claim ids are used only
to match labels, never by the rules):

* **citation recall (in scope)**: required clauses that the coverage rules
  select, over required clauses this task decides. C-04 (fraud review) is
  decided after fraud and consistency analysis, so it is reported as deferred,
  not as a miss;
* **retrieval recall@k**: clauses selected by the rules that their retrieval
  query ranks in the top k; **MRR**: mean reciprocal rank of those clauses;
* **probe accuracy@1**: one paraphrased question per clause (no wording copied
  from the clause) must retrieve that clause first. Checks the retriever
  itself, independently of the claims.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vericlaim.contract.analysis import ContractAnalysis, ContractAnalyzer
from vericlaim.contract.coverage import CLAUSE_FRAUD_REVIEW
from vericlaim.contract.retrieval import HybridRetriever
from vericlaim.models.processing import ProcessingResult

DEFERRED_CLAUSES = {CLAUSE_FRAUD_REVIEW: "decided after fraud and consistency analysis (Tasks 07-08)"}

CLAUSE_PROBES = {
    "C-01": "Is damage from a crash with another car paid for during the insured period?",
    "C-02": "My engine broke down on its own, nobody hit the car. Am I insured?",
    "C-03": "What happens if I do not send photos or a quote for the repairs?",
    "C-04": "The dates and the invoice in the file contradict each other; is the case investigated?",
    "C-05": "How much of the repair bill do I pay myself when my claim is accepted?",
}


@dataclass
class ClaimEvaluation:
    claim_id: str
    status: str
    applicable: list[str]
    required: list[str]
    found: list[str]
    missed: list[str]
    deferred: list[str]
    ranks: dict[str, int | None]
    warnings: list[str] = field(default_factory=list)


@dataclass
class EvaluationReport:
    top_k: int
    retrieval_mode: str
    claims: list[ClaimEvaluation]
    probes: dict[str, list[str]]  # clause id -> ranked clause ids for its probe

    @property
    def citation_recall(self) -> float | None:
        in_scope = sum(len(c.found) + len(c.missed) for c in self.claims)
        return None if in_scope == 0 else sum(len(c.found) for c in self.claims) / in_scope

    @property
    def retrieval_recall(self) -> float | None:
        ranks = [r for c in self.claims for r in c.ranks.values()]
        return None if not ranks else sum(r is not None for r in ranks) / len(ranks)

    @property
    def mrr(self) -> float | None:
        ranks = [r for c in self.claims for r in c.ranks.values()]
        return None if not ranks else sum(1 / r for r in ranks if r) / len(ranks)

    @property
    def probe_accuracy(self) -> float | None:
        if not self.probes:
            return None
        return sum(bool(hits) and hits[0] == cid for cid, hits in self.probes.items()) / len(self.probes)

    @property
    def passed(self) -> bool:
        return all(not c.missed for c in self.claims)

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "top_k": self.top_k, "retrieval_mode": self.retrieval_mode,
            "citation_recall_in_scope": self.citation_recall, "retrieval_recall_at_k": self.retrieval_recall,
            "mrr": self.mrr, "probe_accuracy_at_1": self.probe_accuracy,
            "deferred_clauses": DEFERRED_CLAUSES,
            "claims": [c.__dict__ for c in self.claims],
            "probes": self.probes,
        }


def load_expected(path: str | Path) -> dict[str, dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {item["claim_id"]: item for item in data}


def evaluate_claim(result: ProcessingResult, analysis: ContractAnalysis | None,
                   expected: dict[str, Any] | None) -> ClaimEvaluation:
    required = list((expected or {}).get("required_citations", []))
    applicable = list(analysis.coverage.applicable_clauses) if analysis else []
    deferred = [c for c in required if c in DEFERRED_CLAUSES]
    in_scope = [c for c in required if c not in DEFERRED_CLAUSES]
    return ClaimEvaluation(
        claim_id=result.claim_id or "(no id)", status=result.processing_status.value, applicable=applicable,
        required=required, found=[c for c in in_scope if c in applicable],
        missed=[c for c in in_scope if c not in applicable], deferred=deferred,
        ranks={c: analysis.retrieval_rank(c) for c in applicable} if analysis else {},
        warnings=list(analysis.warnings) if analysis else [],
    )


def probe(retriever: HybridRetriever, top_k: int) -> dict[str, list[str]]:
    return {cid: [h.clause_id for h in retriever.search(q, top_k)]
            for cid, q in CLAUSE_PROBES.items() if cid in retriever.index}


def evaluate(results: list[ProcessingResult], analyzer: ContractAnalyzer,
             expected: dict[str, dict[str, Any]]) -> EvaluationReport:
    claims = []
    for result in results:
        analysis = analyzer.analyze(result.evidence_store) if result.evidence_store is not None else None
        claims.append(evaluate_claim(result, analysis, expected.get(result.claim_id or "")))
    return EvaluationReport(top_k=analyzer.top_k, retrieval_mode=analyzer.retriever.mode, claims=claims,
                            probes=probe(analyzer.retriever, analyzer.top_k))
