"""Tests of ``vericlaim.rag``: chunking, tokenization, BM25, hybrid fusion, reranking, evidences.

All tests run without the ``ml`` extra: dense components are replaced by small fakes. One
opt-in test (``-m live``) loads the real bge models when ``sentence-transformers`` is installed.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vericlaim.config import REPO_ROOT, Settings
from vericlaim.rag import (
    ContractParseError,
    ContractRetriever,
    build_retriever,
    incident_query,
    load_contract,
    parse_contract,
    to_evidences,
    tokenize,
)
from vericlaim.rag.text import stem
from vericlaim.schemas import Claim, EvidenceStore, assert_conforms

CONTRACT = REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
SYNTH_DIR = REPO_ROOT / "data" / "synthetic-dataset"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def bm25() -> ContractRetriever:
    """BM25-only retriever on the real contract (no ml extra needed)."""
    return build_retriever(Settings(_env_file=None, rag_use_dense=False))  # type: ignore[call-arg]


@pytest.fixture(scope="module")
def claims() -> dict[str, Claim]:
    """The 4 synthetic claims with their policies."""
    policies = _load(SYNTH_DIR / "policies.json")
    return {
        r["claim_id"]: Claim.from_synthetic(r, policies) for r in _load(SYNTH_DIR / "claims.json")
    }


# --- chunking -----------------------------------------------------------------------------------


def test_contract_is_split_into_clauses() -> None:
    """The real contract gives 5 clauses C-01..C-05 with titles, text and source refs."""
    clauses = load_contract(CONTRACT)
    assert [c.clause_id for c in clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert clauses[0].title == "Collision damage"
    assert clauses[1].text.startswith("Mechanical failure without an insured collision")
    assert "`" not in clauses[1].text  # inline code markers removed
    assert clauses[4].source_ref == "auto-policy-synthetic.md#C-05"


@pytest.mark.parametrize(
    ("markdown", "error"),
    [
        ("# Title only\n\nNo clause here.", "no '## Clause"),
        ("## Clause C-01 - A\n\ntext\n\n## Clause C-01 - B\n\ntext", "duplicated"),
        ("## Clause C-01 - Empty\n\n## Clause C-02 - B\n\ntext", "has no text"),
    ],
)
def test_malformed_contracts_are_rejected(markdown: str, error: str) -> None:
    """Malformed contracts raise an explicit ``ContractParseError``."""
    with pytest.raises(ContractParseError, match=error):
        parse_contract(markdown)


def test_missing_contract_file(tmp_path: Path) -> None:
    """A missing file raises ``ContractParseError`` without exposing the full path."""
    with pytest.raises(ContractParseError, match="not found: nope.md"):
        load_contract(tmp_path / "nope.md")


# --- tokenization -------------------------------------------------------------------------------


def test_tokenize_normalizes_and_splits() -> None:
    """Accents, case, snake_case and stopwords are handled."""
    assert tokenize("Dommages collision_damage à l'Été") == ["dommag", "collision", "damag", "ete"]
    assert tokenize("the of and") == []


@pytest.mark.parametrize(
    ("a", "b"),
    [("covered", "cover"), ("estimated", "estimate"), ("damages", "damage"), ("parking", "park")],
)
def test_stemming_groups_word_forms(a: str, b: str) -> None:
    """Inflected forms share a stem."""
    assert stem(a) == stem(b)


# --- BM25 retrieval on the real cases -----------------------------------------------------------


@pytest.mark.parametrize(
    ("claim_id", "expected"),
    [
        ("CLM-SYN-001", "C-01"),
        ("CLM-SYN-002", "C-01"),
        ("CLM-SYN-003", "C-01"),
        ("CLM-SYN-004", "C-02"),
    ],
)
def test_incident_query_finds_the_coverage_clause(
    bm25: ContractRetriever, claims: dict[str, Claim], claim_id: str, expected: str
) -> None:
    """Collisions retrieve C-01 first; the engine failure retrieves the exclusion C-02 first."""
    hits = bm25.retrieve(incident_query(claims[claim_id]))
    assert hits[0].clause.clause_id == expected
    assert hits[0].method == "bm25" and hits[0].confidence == pytest.approx(0.95)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("missing repair estimate, no evidence of the damage", "C-03"),
        ("contradiction between the declared date and the repair estimate", "C-04"),
        ("deductible subtracted from the eligible repair amount", "C-05"),
        ("incident date within the policy effective dates", "C-01"),
    ],
)
def test_finding_queries_retrieve_the_right_clause(
    bm25: ContractRetriever, query: str, expected: str
) -> None:
    """Queries built from other agents' findings retrieve C-03, C-04 and C-05."""
    assert bm25.retrieve(query)[0].clause.clause_id == expected


def test_unrelated_or_empty_queries_return_nothing(bm25: ContractRetriever) -> None:
    """In BM25-only mode, no lexical overlap means no hit (no noise for the arbiter)."""
    assert bm25.retrieve("weather forecast in Paris") == []
    assert bm25.retrieve("the of and") == []
    assert bm25.retrieve("collision", top_k=0) == []


def test_top_k_and_ordering(bm25: ContractRetriever) -> None:
    """At most ``top_k`` hits, sorted by decreasing score, confidences in [0.5, 0.95]."""
    hits = bm25.retrieve("collision damage repair estimate deductible evidence", top_k=4)
    assert len(hits) == 4
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True)
    assert all(0.5 <= h.confidence <= 0.95 for h in hits)
    assert bm25.get("C-03") is not None and bm25.get("C-99") is None


# --- hybrid fusion and reranking with fakes ----------------------------------------------------


class KeywordEncoder:
    """Fake bi-encoder: one dimension per concept, detected by keywords (FR + EN)."""

    CONCEPTS = (
        ("collision", "choc", "accrochage"),
        ("mechanical", "panne", "moteur", "engine"),
        ("evidence", "preuve", "justificatif"),
        ("fraud", "contradiction", "fraude"),
        ("deductible", "franchise"),
    )

    def _vec(self, text: str) -> list[float]:
        low = text.lower()
        return [1.0 if any(k in low for k in words) else 0.0 for words in self.CONCEPTS]

    def encode_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def encode_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class PreferClause:
    """Fake reranker that strongly prefers passages containing a marker word."""

    def __init__(self, marker: str) -> None:
        self.marker = marker.lower()

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [4.0 if self.marker in p.lower() else -4.0 for p in passages]


def test_hybrid_retrieves_across_languages() -> None:
    """The dense side finds C-02 for a French query that BM25 alone cannot match."""
    clauses = load_contract(CONTRACT)
    lexical = ContractRetriever(clauses)
    assert lexical.retrieve("panne moteur") == []
    hybrid = ContractRetriever(clauses, encoder=KeywordEncoder())
    hits = hybrid.retrieve("panne moteur", top_k=2)
    assert hybrid.method == "hybrid"
    assert hits[0].clause.clause_id == "C-02"
    assert hits[0].dense_rank == 1 and hits[0].bm25_rank is None  # no lexical match


def test_reranker_reorders_candidates() -> None:
    """The cross-encoder has the final word; its logit is mapped to confidence by sigmoid."""
    clauses = load_contract(CONTRACT)
    retriever = ContractRetriever(
        clauses, encoder=KeywordEncoder(), reranker=PreferClause("deductible")
    )
    hits = retriever.retrieve("collision damage claim", top_k=2)
    assert retriever.method == "hybrid+rerank"
    assert hits[0].clause.clause_id == "C-05"
    assert hits[0].rerank_score == 4.0 and hits[0].confidence == pytest.approx(0.982, abs=1e-3)


def test_retriever_needs_clauses() -> None:
    """An empty contract cannot be indexed."""
    with pytest.raises(ValueError):
        ContractRetriever([])


# --- evidences ----------------------------------------------------------------------------------


def test_hits_become_valid_contract_evidences(bm25: ContractRetriever) -> None:
    """Hits map to unique ``ev-contract-c-XX`` evidences that pass the official schema."""
    hits = bm25.retrieve("collision damage deductible") + bm25.retrieve("deductible amount")
    evidences = to_evidences(hits)
    ids = [e.evidence_id for e in evidences]
    assert len(ids) == len(set(ids))
    c05 = next(e for e in evidences if e.attributes["clause_id"] == "C-05")
    assert c05.evidence_id == "ev-contract-c-05"
    assert c05.source_type == "contract" and c05.source_ref == "auto-policy-synthetic.md#C-05"
    assert c05.claim.startswith("Clause C-05 (Deductible):")
    store = EvidenceStore(
        claim_id="CLM-TEST",
        evidences=evidences,
        fraud={"score": 0, "signals": []},
        consistency={"status": "consistent", "issues": []},
    )
    assert_conforms(store.to_contract_dict())


def test_build_retriever_falls_back_to_bm25_without_ml() -> None:
    """With dense enabled but models unavailable, the retriever still works in BM25 mode."""
    settings = Settings(_env_file=None, rag_dense_model="not-a-real/model-xyz")  # type: ignore[call-arg]
    retriever = build_retriever(settings)
    assert retriever.method == "bm25"
    assert retriever.retrieve("deductible")[0].clause.clause_id == "C-05"


# --- optional: real bge models --------------------------------------------------------------------


@pytest.mark.live
@pytest.mark.skipif(os.getenv("VERICLAIM_LIVE_ML") != "1", reason="set VERICLAIM_LIVE_ML=1")
def test_real_bge_models(claims: dict[str, Claim]) -> None:
    """With the ml extra installed, hybrid+rerank retrieves the right coverage clauses."""
    pytest.importorskip("sentence_transformers")
    retriever = build_retriever(Settings(_env_file=None))  # type: ignore[call-arg]
    assert retriever.method == "hybrid+rerank"
    assert retriever.retrieve(incident_query(claims["CLM-SYN-001"]))[0].clause.clause_id == "C-01"
    assert retriever.retrieve(incident_query(claims["CLM-SYN-004"]))[0].clause.clause_id == "C-02"
