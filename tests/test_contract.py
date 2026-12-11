"""Tests for clause parsing, retrieval and citation validation."""

import pytest

from vericlaim.contracts.evidence import Evidence, EvidenceStore
from vericlaim.contracts.errors import ErrorState
from vericlaim.reasoning.citation_validator import CitationLevel, CitationValidator
from vericlaim.reasoning.clauses import load_clause_registry, parse_clauses
from vericlaim.reasoning.rerank import DenseReranker
from vericlaim.reasoning.retrieval import ClauseRetriever, tokenize


@pytest.fixture(scope="module")
def registry(synthetic_dir):
    return load_clause_registry(
        synthetic_dir / "contracts" / "auto-policy-synthetic.md"
    )


@pytest.fixture(scope="module")
def retriever(registry):
    return ClauseRetriever(registry)


def _store(*entries: Evidence) -> EvidenceStore:
    return EvidenceStore(claim_id="CLM-TEST-001", evidences=list(entries))


def _evidence(evidence_id: str, claim: str, attributes: dict | None = None) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        source_type="form",
        claim=claim,
        confidence=1.0,
        attributes=attributes or {},
    )


def test_registry_parses_all_clauses(registry):
    assert len(registry) == 5
    assert registry.ids() == {"C-01", "C-02", "C-03", "C-04", "C-05"}
    assert registry.get("C-05").title == "Deductible"
    assert "deductible" in registry.get("C-05").text.lower()
    assert registry.get("C-99") is None


def test_registry_requires_clause_headings():
    with pytest.raises(ValueError):
        parse_clauses("# Not a contract\n\nSome text.")


def test_registry_supports_third_level_headings():
    text = "### Clause C-01 - Collision\n\nCovered when declared."

    registry = parse_clauses(text)

    assert registry.ids() == {"C-01"}
    assert "Covered" in registry.get("C-01").text


def test_tokenize_filters_stopwords_and_accents():
    tokens = tokenize("Le sinistre déclaré est couvert en 2026")

    assert "le" not in tokens
    assert "est" not in tokens
    assert "declare" in tokens
    assert "2026" in tokens


def test_retrieval_ranks_relevant_clauses(retriever):
    results = retriever.search("mechanical failure excluded", top_k=2)

    assert results
    assert results[0].clause.clause_id == "C-02"


def test_retrieval_respects_top_k(retriever):
    results = retriever.search("collision damage deductible", top_k=2)

    assert len(results) == 2


def test_retrieval_returns_nothing_for_unknown_terms(retriever):
    assert retriever.search("xyzzy plugh quux") == []


def test_dense_reranker_falls_back_when_unavailable(retriever, monkeypatch):
    candidates = retriever.search("collision damage", top_k=2)
    reranker = DenseReranker()

    monkeypatch.setattr(reranker, "_ensure_model", lambda: False)
    reranked, used_dense = reranker.rerank("collision damage", candidates)

    assert used_dense is False
    assert [item.clause.clause_id for item in reranked] == [
        item.clause.clause_id for item in candidates
    ]


def test_dense_reranker_blends_scores(retriever):
    candidates = retriever.search("collision damage", top_k=2)
    first, second = candidates

    class StubModel:
        def encode(self, texts, normalize_embeddings=True):
            return [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]

    reranker = DenseReranker()
    reranker._model = StubModel()  # type: ignore[assignment]

    reranked, used_dense = reranker.rerank("collision damage", [first, second])

    assert used_dense is True
    assert [item.clause.clause_id for item in reranked] == [
        first.clause.clause_id,
        second.clause.clause_id,
    ]


def test_validator_accepts_valid_citations(registry):
    store = _store(
        _evidence(
            "ev-form-incident-date",
            "La date du sinistre declaree est le 2026-11-17.",
            {"incident_date": "2026-11-17"},
        )
    )
    validator = CitationValidator(store, registry)

    check = validator.validate(
        ["ev-form-incident-date", "C-01"],
        decision_text="Le sinistre du 2026-11-17 est couvert.",
        min_clauses=1,
    )

    assert check.valid is True
    assert check.evidence_citations == 1
    assert check.clause_citations == 1


def test_validator_rejects_unknown_evidence(registry):
    validator = CitationValidator(_store(), registry)

    check = validator.validate(["ev-unknown", "C-01"], min_clauses=1)

    assert check.valid is False
    assert check.issues[0].level is CitationLevel.EXISTENCE


def test_validator_rejects_unknown_clause(registry):
    store = _store(_evidence("ev-form-incident-date", "La date du sinistre."))
    validator = CitationValidator(store, registry)

    check = validator.validate(["ev-form-incident-date", "C-99"], min_clauses=1)

    assert check.valid is False
    assert any(issue.level is CitationLevel.CLAUSE for issue in check.issues)


def test_validator_rejects_duplicate_citations(registry):
    store = _store(_evidence("ev-form-incident-date", "La date du sinistre."))
    validator = CitationValidator(store, registry)

    check = validator.validate(
        ["ev-form-incident-date", "ev-form-incident-date", "C-01"], min_clauses=1
    )

    assert check.valid is False
    assert any("double" in issue.message for issue in check.issues)


def test_validator_enforces_minimums(registry):
    validator = CitationValidator(_store(), registry)

    check = validator.validate([], min_evidence=1, min_clauses=1)

    assert check.valid is False
    assert {issue.level for issue in check.issues} == {
        CitationLevel.EXISTENCE,
        CitationLevel.CLAUSE,
    }


def test_validator_checks_textual_support(registry):
    store = _store(
        _evidence(
            "ev-form-incident-date",
            "La date du sinistre declaree est le 2026-11-17.",
            {"incident_date": "2026-11-17"},
        )
    )
    validator = CitationValidator(store, registry)

    supported = validator.validate(
        ["ev-form-incident-date", "C-01"],
        decision_text="Le sinistre du 2026-11-17 est couvert.",
        min_clauses=1,
    )
    unsupported = validator.validate(
        ["ev-form-incident-date", "C-01"],
        decision_text="Aucun commentaire utile.",
        min_clauses=1,
    )

    assert supported.valid is True
    assert unsupported.valid is False
    assert any(
        issue.level is CitationLevel.SUPPORT for issue in unsupported.issues
    )


def test_validator_error_state(registry):
    check = CitationValidator(_store(), registry).validate([])

    assert check.error_state is ErrorState.CITATION_INVALID
