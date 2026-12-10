"""Task 05: contract clause index, hybrid retrieval, coverage rules, contract evidences."""

from __future__ import annotations

import builtins
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from vericlaim.config import CONTRACT_TEXT_PATH, DEFAULT_EMBEDDING_MODEL, REPO_ROOT, Settings, get_settings
from vericlaim.contract import (
    ContractAnalysisError,
    ContractAnalyzer,
    ContractFileError,
    HybridRetriever,
    assess,
    assess_coverage,
    build_queries,
    build_retriever,
    clause_evidence,
    load_contract,
    parse_contract,
    tokenize,
)
from vericlaim.contract import retrieval as retrieval_module
from vericlaim.contract.evaluate import CLAUSE_PROBES, evaluate, evaluate_claim, load_expected, probe
from vericlaim.intake import load_policies
from vericlaim.models.evidence import Evidence, EvidenceStatus, EvidenceStore, SourceType
from vericlaim.models.processing import ProcessingStatus
from vericlaim.pipeline import Orchestrator, is_provisional
from vericlaim.pipeline.store import assemble_store_dict
from vericlaim.validation import validate_evidence_store

DATA = REPO_ROOT / "data"
CLAIMS_FILE = DATA / "synthetic-dataset" / "claims.json"
SAMPLE_CLAIM = DATA / "sample-claim" / "claim.json"
EXPECTED_FILE = DATA / "synthetic-dataset" / "expected-results.json"
CONTRACT_REF = "data/synthetic-dataset/contracts/auto-policy-synthetic.md"


# --- Fixtures and helpers -------------------------------------------------------------------------

@pytest.fixture(scope="module")
def index():
    return load_contract()


@pytest.fixture(scope="module")
def bm25(index):
    return HybridRetriever(index)


@pytest.fixture(scope="module")
def analyzer(bm25):
    return ContractAnalyzer(retriever=bm25)


@pytest.fixture(scope="module")
def settings():
    return Settings(llm_api_key=None, llm_model=None, runs_dir=Path("unused"), embedding_model=None)


@pytest.fixture(scope="module")
def stores(settings):
    """Extraction stores (Task 04 pipeline, no contract step) for the 4 synthetic claims and the sample."""
    orchestrator = Orchestrator(policies=load_policies(), settings=settings)
    results = orchestrator.process_file(CLAIMS_FILE) + orchestrator.process_file(SAMPLE_CLAIM)
    return {r.claim_id: r.evidence_store for r in results}


def ev(evidence_id, source_type=SourceType.FORM, status=None, **attributes):
    if status is not None:
        attributes["status"] = status
    return Evidence(evidence_id=evidence_id, source_type=source_type, source_ref="test#ref",
                    claim=f"fact {evidence_id}", confidence=1.0, attributes=attributes)


def policy_facts(effective_from="2026-01-01", effective_to="2026-12-31", coverage=("collision_damage",),
                 deductible=300.0):
    facts = [ev("ev-policy-reference", SourceType.CONTRACT, policy_id="POL-T")]
    if effective_from:
        facts.append(ev("ev-policy-effective-from", SourceType.CONTRACT, effective_from=effective_from))
    if effective_to:
        facts.append(ev("ev-policy-effective-to", SourceType.CONTRACT, effective_to=effective_to))
    if coverage is not None:
        facts.append(ev("ev-policy-coverage", SourceType.CONTRACT, coverage=list(coverage)))
    if deductible is not None:
        facts.append(ev("ev-policy-deductible", SourceType.CONTRACT, deductible_eur=deductible))
    return facts


def make_store(*, incident_date="2026-11-17", incident_type="collision", description="Rear impact in traffic.",
               estimate="ok", extra=(), claim_id="CLM-TEST", **policy):
    facts = []
    if incident_date:
        facts.append(ev("ev-form-incident-date", incident_date=incident_date))
    if incident_type:
        facts.append(ev("ev-form-incident-type", incident_type=incident_type))
    else:
        facts.append(ev("ev-form-missing-incident-type", status="missing", missing="incident_type"))
    if description:
        facts.append(ev("ev-form-description", description=description))
    facts += policy_facts(**policy)
    if estimate == "ok":
        facts += [ev("ev-pdf-document", SourceType.PDF, document_type="repair_estimate"),
                  ev("ev-pdf-estimate-amount", SourceType.PDF, amount_eur=1200.0)]
    elif estimate == "unreadable":
        facts += [ev("ev-pdf-document", SourceType.PDF, document_type="repair_estimate"),
                  ev("ev-pdf-estimate-amount", SourceType.PDF, status="extraction_failed", reason="no amount")]
    elif estimate == "missing":
        facts.append(ev("ev-form-missing-repair-estimate", status="missing", missing="repair_estimate"))
    facts += list(extra)
    return EvidenceStore.model_validate(assemble_store_dict(claim_id, facts))


class FakeEmbedder:
    """Deterministic 'semantic' vectors: one dimension per concept, synonyms share a dimension."""

    name = "fake"
    CONCEPTS = [("collision", "crash", "impact", "accident"), ("mechanical", "engine", "breakdown"),
                ("evidence", "photo", "proof", "quote"), ("fraud", "contradiction", "suspicious"),
                ("deductible", "excess", "pay myself")]

    def __init__(self, fail_documents=False, fail_queries=False, wrong_count=False):
        self.fail_documents, self.fail_queries, self.wrong_count = fail_documents, fail_queries, wrong_count

    def _vec(self, text):
        text = text.lower()
        v = np.array([sum(text.count(w) for w in words) for words in self.CONCEPTS], dtype=np.float32) + 0.01
        return v / np.linalg.norm(v)

    def encode_documents(self, texts):
        if self.fail_documents:
            raise RuntimeError("model crashed")
        vectors = np.stack([self._vec(t) for t in texts])
        return vectors[:-1] if self.wrong_count else vectors

    def encode_queries(self, texts):
        if self.fail_queries:
            raise RuntimeError("query encoding failed")
        return np.stack([self._vec(t) for t in texts])


# --- A. Clause index ------------------------------------------------------------------------------

def test_contract_has_five_whole_clauses_in_order(index):
    assert index.ids == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert [c.title for c in index] == ["Collision damage", "Mechanical failure", "Evidence requirement",
                                        "Fraud review", "Deductible"]
    assert len(index) == 5 and "C-03" in index and "C-09" not in index


def test_clause_text_is_exact_and_complete(index):
    raw = CONTRACT_TEXT_PATH.read_text(encoding="utf-8")
    for clause in index:
        assert clause.text in raw and "##" not in clause.text and clause.text == clause.text.strip()
    assert index.get("C-02").text == ("Mechanical failure without an insured collision is excluded from "
                                      "`collision_damage` coverage.")
    assert "Missing evidence does not prove fraud" in index.get("C-03").text  # the negation stays in the unit


def test_clause_references_are_repo_relative(index):
    clause = index.get("C-04")
    assert clause.source_ref == f"{CONTRACT_REF}#clause-c-04"
    assert clause.evidence_id == "ev-contract-c-04" and clause.anchor == "clause-c-04"
    assert index.source == CONTRACT_REF and ":" not in clause.source_ref.split("#")[0]


def test_parser_keeps_multi_paragraph_clauses_whole():
    text = ("# Policy\nPreamble text.\n\n## Clause C-01 - First\n\nPara one.\n\n### Detail\nPara two, not C-02.\n\n"
            "## Clause C-02 – Second\nOnly this.\n\n## Annex\nNot a clause.\n")
    parsed = parse_contract(text, "x.md")
    assert parsed.ids == ["C-01", "C-02"]
    assert parsed.get("C-01").text == "Para one.\n\n### Detail\nPara two, not C-02."
    assert parsed.get("C-02").text == "Only this." and parsed.get("C-02").title == "Second"


def test_parser_accepts_colon_and_em_dash_headings():
    parsed = parse_contract("## Clause C-07: Glass\nGlass text.\n## Clause C-08 — Theft\nTheft text.", "x.md")
    assert parsed.ids == ["C-07", "C-08"] and parsed.get("C-07").title == "Glass"


@pytest.mark.parametrize("text, message", [
    ("## Clause C-01 - A\nOne.\n## Clause C-01 - B\nTwo.", "more than once"),
    ("## Clause C-01 - A\n\n## Clause C-02 - B\nTwo.", "has no text"),
    ("# Only a title\nNo clauses here.", "no clause found"),
])
def test_parser_rejects_malformed_contracts(text, message):
    with pytest.raises(ContractFileError, match=message):
        parse_contract(text, "bad.md")


def test_missing_contract_file_is_a_setup_error(tmp_path):
    with pytest.raises(ContractFileError, match="cannot read contract"):
        load_contract(tmp_path / "nope.md")


def test_unknown_clause_lookup_raises(index):
    with pytest.raises(KeyError, match="C-09"):
        index.get("C-09")


# --- B. Tokenizer and BM25 ------------------------------------------------------------------------

def test_tokenize_normalises_text():
    assert tokenize("Mechanical failure WITHOUT an insured collision_damage") == [
        "mechanical", "failure", "without", "insured", "collision", "damage"]
    assert tokenize("The dates, not the contradictions.") == ["date", "not", "contradiction"]
    assert tokenize("glass claims") == ["glass", "claim"]  # plural folded, "ss" kept


@pytest.mark.parametrize("query, expected", [
    ("mechanical failure of the engine", "C-02"),
    ("deductible subtracted from the repair amount", "C-05"),
    ("contradictions require a fraud review", "C-04"),
    ("missing evidence and description of the incident", "C-03"),
    ("collision within the policy effective dates", "C-01"),
])
def test_bm25_ranks_the_matching_clause_first(bm25, query, expected):
    assert bm25.search(query)[0].clause_id == expected


def test_bm25_mode_has_no_dense_information(bm25):
    hits = bm25.search("deductible", top_k=2)
    assert bm25.mode == "bm25" and len(hits) <= 2
    assert [h.rank for h in hits] == list(range(1, len(hits) + 1))
    assert all(h.dense_rank is None and h.dense_score is None for h in hits)


def test_query_without_shared_words_returns_nothing_in_bm25_mode(bm25):
    assert bm25.search("zzz qqq") == []


@pytest.mark.parametrize("query, top_k", [("", 3), ("   ", 3), ("deductible", 0)])
def test_empty_query_or_zero_depth_returns_nothing(bm25, query, top_k):
    assert bm25.search(query, top_k) == []


def test_retrieval_is_deterministic(bm25):
    assert bm25.search("collision damage coverage", 5) == bm25.search("collision damage coverage", 5)


# --- C. Hybrid retrieval (fake embedder) ----------------------------------------------------------

def test_dense_retrieval_finds_synonyms_bm25_misses(index):
    hybrid = HybridRetriever(index, FakeEmbedder())
    assert hybrid.mode == "hybrid" and hybrid.dense_error is None
    assert HybridRetriever(index).search("engine breakdown") == []  # no shared word
    hits = hybrid.search("engine breakdown", top_k=5)
    assert hits[0].clause_id == "C-02" and hits[0].bm25_rank is None and hits[0].dense_rank == 1
    assert len(hits) == 5  # dense ranks every clause


def test_rrf_score_is_the_sum_of_reciprocal_ranks(index):
    hybrid = HybridRetriever(index, FakeEmbedder())
    for hit in hybrid.search("collision damage coverage", top_k=5):
        expected = sum(1 / (60 + r) for r in (hit.bm25_rank, hit.dense_rank) if r is not None)
        assert hit.score == pytest.approx(expected, abs=1e-6)


def test_symmetric_rank_ties_are_broken_by_dense_score(index):
    class Swapped(FakeEmbedder):
        def encode_queries(self, texts):  # dense prefers C-01, keywords prefer C-02
            return np.stack([self._vec("collision crash impact")])

    hits = HybridRetriever(index, Swapped()).search("mechanical failure without an insured collision", 5)
    top = {h.clause_id: h for h in hits[:2]}
    assert set(top) == {"C-01", "C-02"} and hits[0].score == hits[1].score
    assert hits[0].clause_id == "C-01"  # the higher dense score wins, not contract order luck


@pytest.mark.parametrize("embedder", [FakeEmbedder(fail_documents=True), FakeEmbedder(wrong_count=True)])
def test_broken_embedder_falls_back_to_bm25(index, embedder):
    retriever = HybridRetriever(index, embedder)
    assert retriever.mode == "bm25" and "dense encoding failed" in retriever.dense_error
    assert retriever.search("deductible")[0].clause_id == "C-05"


def test_query_encoding_failure_degrades_that_query_only(index):
    retriever = HybridRetriever(index, FakeEmbedder(fail_queries=True))
    hits = retriever.search("deductible")
    assert retriever.mode == "hybrid" and hits[0].clause_id == "C-05" and hits[0].dense_rank is None


def test_build_retriever_reports_why_dense_is_off(index, monkeypatch):
    assert build_retriever(index, None).dense_error == "dense retrieval disabled by configuration"
    monkeypatch.setattr(retrieval_module, "load_embedder", lambda name: (None, f"embedding model '{name}' unavailable"))
    retriever = build_retriever(index, "some/model")
    assert retriever.mode == "bm25" and "unavailable" in retriever.dense_error


def test_bm25_works_without_sentence_transformers(index, monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    retriever = build_retriever(index, "unused/missing-dependency-test")
    assert retriever.mode == "bm25" and "sentence-transformers is not installed" in retriever.dense_error
    assert retriever.search("deductible")[0].clause_id == "C-05"


def test_sentence_transformers_is_an_optional_requirement():
    required = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    optional = (REPO_ROOT / "requirements-optional.txt").read_text(encoding="utf-8").splitlines()
    assert all(not line.partition("#")[0].strip().startswith("sentence-transformers") for line in required)
    assert any(line.partition("#")[0].strip().startswith("sentence-transformers") for line in optional)


def test_embedding_model_setting(monkeypatch):
    monkeypatch.delenv("VERICLAIM_EMBEDDING_MODEL", raising=False)
    assert get_settings().embedding_model == DEFAULT_EMBEDDING_MODEL == "BAAI/bge-small-en-v1.5"
    for value in ("none", "OFF", "bm25"):
        monkeypatch.setenv("VERICLAIM_EMBEDDING_MODEL", value)
        assert get_settings().embedding_model is None
    monkeypatch.setenv("VERICLAIM_EMBEDDING_MODEL", "other/model")
    assert get_settings().embedding_model == "other/model"


# --- D. Coverage rules on the pipeline stores ------------------------------------------------------

@pytest.mark.parametrize("claim_id, clauses, found, active, guarantee, excluded, deductible", [
    ("CLM-SYN-001", ["C-01", "C-05"], True, True, True, False, 300.0),
    ("CLM-SYN-002", ["C-01", "C-03", "C-05"], True, True, True, False, 500.0),
    ("CLM-SYN-003", ["C-01", "C-05"], True, True, True, False, 750.0),
    ("CLM-SYN-004", ["C-02"], True, True, False, True, 0.0),
    ("CLM-DEMO-001", [], False, None, None, False, 300.0),
])
def test_coverage_on_the_dev_cases(stores, claim_id, clauses, found, active, guarantee, excluded, deductible):
    result = assess_coverage(stores[claim_id])
    assert result.applicable_clauses == clauses
    assert (result.policy_found, result.policy_active_on_incident_date) == (found, active)
    assert (result.guarantee_present, result.exclusion_applies) == (guarantee, excluded)
    assert result.deductible_eur == deductible
    assert set(result.evidence_ids) <= stores[claim_id].ids()


def test_missing_estimate_engages_c03(stores):
    assessment = assess(stores["CLM-SYN-002"])
    assert "ev-form-missing-repair-estimate" in assessment.bases["C-03"].evidence_ids
    assert assessment.evidence_gaps == ("repair_estimate missing",)


def test_exclusion_case_explains_both_failures(stores):
    assessment = assess(stores["CLM-SYN-004"])
    assert "mechanical_failure" in assessment.bases["C-02"].reason
    assert any("does not list collision_damage" in n for n in assessment.result.notes)


def test_demo_claim_states_what_cannot_be_checked(stores):
    notes = " ".join(assess_coverage(stores["CLM-DEMO-001"]).notes)
    assert "not in the policy registry" in notes and "incident type is not stated" in notes


def test_c04_is_never_decided_by_coverage(stores):
    for store in stores.values():
        result = assess_coverage(store)
        assert "C-04" not in result.applicable_clauses
        assert any("C-04" in n and "fraud and consistency" in n for n in result.notes)


def test_coverage_is_blind_and_ignores_the_claim_id(stores, monkeypatch):
    store = stores["CLM-SYN-001"]
    renamed = store.model_copy(update={"claim_id": "CLM-OTHER"})

    def no_files(*args, **kwargs):
        raise AssertionError("coverage rules must not read files")

    monkeypatch.setattr(builtins, "open", no_files)
    monkeypatch.setattr(Path, "read_text", no_files)
    assert assess_coverage(renamed) == assess_coverage(store)


# --- D2. Coverage rules on hand-built stores ------------------------------------------------------

def test_incident_before_policy_start_fails_c01():
    assessment = assess(make_store(incident_date="2025-12-31"))
    result = assessment.result
    assert result.policy_active_on_incident_date is False and result.applicable_clauses == ["C-01"]
    assert "effective dates" in assessment.bases["C-01"].reason
    assert any("outside the policy period" in n for n in result.notes)


@pytest.mark.parametrize("incident_date", ["2026-01-01", "2026-12-31"])
def test_policy_period_bounds_are_inclusive(incident_date):
    result = assess_coverage(make_store(incident_date=incident_date))
    assert result.policy_active_on_incident_date is True and result.applicable_clauses == ["C-01", "C-05"]


def test_collision_without_collision_guarantee():
    assessment = assess(make_store(coverage=("third_party_liability",)))
    assert assessment.result.guarantee_present is False and assessment.result.applicable_clauses == ["C-01"]
    assert "does not list" in assessment.bases["C-01"].reason


def test_type_without_a_contract_clause_is_noted_not_guessed():
    result = assess_coverage(make_store(incident_type="theft", coverage=("theft",)))
    assert result.guarantee_present is True
    assert result.applicable_clauses == ["C-05"]  # no clause grants theft cover; the deductible clause is general
    assert any("no contract clause governs incident type 'theft'" in n for n in result.notes)


def test_mechanical_failure_is_excluded_even_with_collision_cover():
    result = assess_coverage(make_store(incident_type="mechanical_failure"))
    assert result.exclusion_applies is True and result.guarantee_present is True
    assert result.applicable_clauses == ["C-02"]


def test_unreadable_estimate_engages_c03():
    assessment = assess(make_store(estimate="unreadable"))
    assert assessment.result.applicable_clauses == ["C-01", "C-03", "C-05"]
    assert {"ev-pdf-document", "ev-pdf-estimate-amount"} <= set(assessment.bases["C-03"].evidence_ids)
    assert "unreadable" in assessment.evidence_gaps[0]


def test_low_quality_ocr_amount_still_counts_as_evidence():
    store = make_store(estimate=None, extra=[
        ev("ev-pdf-document", SourceType.PDF, document_type="repair_estimate"),
        ev("ev-pdf-estimate-amount", SourceType.PDF, status="low_quality", amount_eur=900.0)])
    assert "C-03" not in assess_coverage(store).applicable_clauses


def test_exclusion_and_missing_evidence_both_apply():
    store = make_store(incident_type="mechanical_failure", extra=[
        ev("ev-form-missing-damage-photo", status="missing", missing="damage_photo")])
    assert assess_coverage(store).applicable_clauses == ["C-02", "C-03"]


def test_missing_incident_date_leaves_the_period_unknown():
    result = assess_coverage(make_store(incident_date=None))
    assert result.policy_active_on_incident_date is None and "C-05" not in result.applicable_clauses
    assert any("cannot be checked" in n for n in result.notes)


def test_claimant_deductible_conflict_uses_the_registry():
    store = make_store(extra=[ev("ev-form-policy-deductible", deductible_eur=150.0)])
    result = assess_coverage(store)
    assert result.deductible_eur == 300.0 and "ev-form-policy-deductible" in result.evidence_ids
    assert any("150 EUR but the registry says 300 EUR" in n for n in result.notes)


def test_without_a_deductible_c05_is_not_listed():
    result = assess_coverage(make_store(deductible=None))
    assert result.deductible_eur is None and result.applicable_clauses == ["C-01"]


@pytest.mark.parametrize("deductible", [True, False])
def test_boolean_policy_deductible_is_ignored(deductible):
    result = assess_coverage(make_store(deductible=deductible))
    assert result.deductible_eur is None and result.applicable_clauses == ["C-01"]
    assert "ev-policy-deductible" not in result.evidence_ids


def test_policy_named_only_on_the_form_is_not_found():
    facts = [ev("ev-form-incident-date", incident_date="2026-11-17"),
             ev("ev-form-incident-type", incident_type="collision"),
             ev("ev-policy-reference", policy_id="POL-X"),
             ev("ev-policy-missing-effective-period", status="missing", missing="policy_effective_period")]
    result = assess_coverage(EvidenceStore.model_validate(assemble_store_dict("CLM-T", facts)))
    assert result.policy_found is False and result.policy_active_on_incident_date is None
    assert result.applicable_clauses == ["C-01"] and "C-05" not in result.applicable_clauses


# --- E. Contract evidences ------------------------------------------------------------------------

def test_contract_evidences_carry_the_exact_clause_text(stores, analyzer, index):
    store = stores["CLM-SYN-001"]
    analysis = analyzer.analyze(store)
    assert [e.evidence_id for e in analysis.evidences] == ["ev-contract-c-01", "ev-contract-c-05"]
    for evidence in analysis.evidences:
        clause = index.get(evidence.attributes["clause_id"])
        assert evidence.source_type == SourceType.CONTRACT and evidence.confidence == 1.0
        assert evidence.attributes["text"] == clause.text and clause.text in evidence.claim
        assert evidence.source_ref == clause.source_ref and evidence.status == EvidenceStatus.OK
        assert set(evidence.attributes["basis_evidence_ids"]) <= store.ids()
        assert evidence.attributes["retrieval"]["rank"] in (1, 2, 3)


def test_apply_returns_a_new_valid_store(stores, analyzer):
    store = stores["CLM-SYN-002"]
    before = store.model_dump()
    enriched, analysis = analyzer.apply(store)
    assert store.model_dump() == before  # input untouched
    assert enriched.evidences[:len(store.evidences)] == store.evidences
    assert [e.evidence_id for e in enriched.evidences[len(store.evidences):]] == [
        "ev-contract-c-01", "ev-contract-c-03", "ev-contract-c-05"]
    validate_evidence_store(enriched.to_json_dict())  # official schema + models
    assert enriched.fraud == store.fraud and enriched.consistency == store.consistency
    assert is_provisional(enriched)  # fraud/consistency stay "not assessed"


def test_apply_twice_is_refused(stores, analyzer):
    enriched, _ = analyzer.apply(stores["CLM-SYN-001"])
    with pytest.raises(ContractAnalysisError, match="already holds contract evidences"):
        analyzer.apply(enriched)


def test_rule_selected_clause_is_cited_even_if_retrieval_misses_it(stores, index):
    class NoHits(HybridRetriever):
        def search(self, query, top_k=3):
            return []

    analysis = ContractAnalyzer(retriever=NoHits(index)).analyze(stores["CLM-SYN-004"])
    [evidence] = analysis.evidences
    assert evidence.evidence_id == "ev-contract-c-02" and evidence.attributes["retrieval"]["rank"] is None
    assert any(w.startswith("clause_not_retrieved: C-02") for w in analysis.warnings)


def test_bm25_only_mode_is_reported(stores, analyzer):
    analysis = analyzer.analyze(stores["CLM-SYN-001"])
    assert analysis.retrieval_mode == "bm25"
    assert any(w.startswith("retrieval_bm25_only") for w in analysis.warnings)


def test_queries_come_from_facts_not_from_the_claim_id(stores):
    store = stores["CLM-SYN-004"]
    renamed = store.model_copy(update={"claim_id": "CLM-ZZZ"})
    queries = build_queries(store, assess(store))
    assert queries == build_queries(renamed, assess(renamed))
    assert dict(queries)["coverage"].startswith("mechanical failure coverage")
    assert all("CLM" not in q for _, q in queries)


def test_clause_evidence_helper_for_later_steps(index):
    evidence = clause_evidence(index, "C-04", "material contradictions found", ["ev-pdf-estimate-date"])
    assert evidence.evidence_id == "ev-contract-c-04" and evidence.attributes["retrieval"] is None
    with pytest.raises(KeyError):
        clause_evidence(index, "C-99", "nope")


def test_analysis_report_is_json_serialisable(stores, analyzer):
    data = analyzer.analyze(stores["CLM-SYN-002"]).to_json_dict()
    assert json.loads(json.dumps(data))["coverage"]["applicable_clauses"] == ["C-01", "C-03", "C-05"]


def test_claim_with_no_applicable_clause_adds_no_evidence(stores, analyzer):
    analysis = analyzer.analyze(stores["CLM-DEMO-001"])
    assert analysis.evidences == () and analysis.coverage.applicable_clauses == []


# --- F. Orchestrator integration (opt-in) ---------------------------------------------------------

def test_default_pipeline_has_no_contract_step(settings):
    [result] = Orchestrator(settings=settings).process_file(SAMPLE_CLAIM)
    assert result.step("contract_analysis") is None
    assert not any(e.evidence_id.startswith("ev-contract-") for e in result.evidence_store.evidences)


def test_pipeline_with_contract_analysis(settings, analyzer):
    results = Orchestrator(settings=settings, contract_analyzer=analyzer).process_file(CLAIMS_FILE)
    counts = {r.claim_id: r.evidence_count for r in results}
    assert counts == {"CLM-SYN-001": 19, "CLM-SYN-002": 15, "CLM-SYN-003": 19, "CLM-SYN-004": 18}
    for result in results:
        assert result.processing_status == ProcessingStatus.COMPLETED and result.analysis_complete is False
        assert result.step("contract_analysis").status == "ok"
        assert result.steps[-1].name == "contract_analysis"
        assert result.evidence_count == len(result.evidence_store.evidences)
        validate_evidence_store(result.evidence_store.to_json_dict())
        assert any(w.code == "retrieval_bm25_only" for w in result.warnings)


def test_contract_failure_keeps_the_extraction_store(settings):
    class Broken:
        def apply(self, store):
            raise RuntimeError("index corrupted")

    [result] = Orchestrator(settings=settings, contract_analyzer=Broken()).process_file(SAMPLE_CLAIM)
    assert result.processing_status == ProcessingStatus.PARTIAL
    assert result.step("contract_analysis").status == "failed"
    assert result.evidence_store is not None and len(result.evidence_store.evidences) == 16
    assert any(e.source == "contract_analysis" and "index corrupted" in e.message for e in result.errors)
    assert "extraction_failed" not in result.error_states


def test_invalid_claim_skips_contract_analysis(settings, analyzer, tmp_path):
    bad = tmp_path / "claim.json"
    bad.write_text(json.dumps({"claim_id": "CLM-BAD", "policy_id": "POL-UNKNOWN",
                               "incident": {"date": "2026-11-17", "type": "collision", "description": "x"},
                               "estimated_amount_eur": 100, "attachments": []}), encoding="utf-8")
    [result] = Orchestrator(settings=settings, contract_analyzer=analyzer, allowed_root=tmp_path).process_file(bad)
    assert result.processing_status == ProcessingStatus.INVALID_INPUT
    assert result.step("contract_analysis").status == "skipped"


def test_contract_analysis_needs_no_network(settings, analyzer, monkeypatch):
    def blocked(*args, **kwargs):
        raise OSError("network disabled in this test")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    results = Orchestrator(settings=settings, contract_analyzer=analyzer).process_file(CLAIMS_FILE)
    assert all(r.step("contract_analysis").status == "ok" for r in results)


# --- G. Evaluation and command lines -------------------------------------------------------------

def test_evaluation_on_the_synthetic_cases(settings, analyzer):
    results = Orchestrator(settings=settings).process_file(CLAIMS_FILE)
    report = evaluate(results, analyzer, load_expected(EXPECTED_FILE))
    assert report.passed and report.citation_recall == 1.0 and report.retrieval_recall == 1.0
    by_id = {c.claim_id: c for c in report.claims}
    assert by_id["CLM-SYN-003"].deferred == ["C-04"] and by_id["CLM-SYN-003"].found == ["C-01"]
    assert by_id["CLM-SYN-004"].found == ["C-02"] and not any(c.missed for c in report.claims)


def test_evaluation_counts_a_missed_clause(stores, analyzer):
    result = Orchestrator(settings=Settings(llm_api_key=None, llm_model=None, runs_dir=Path("x"),
                                            embedding_model=None)).process_file(SAMPLE_CLAIM)[0]
    claim = evaluate_claim(result, analyzer.analyze(result.evidence_store), {"required_citations": ["C-01", "C-04"]})
    assert claim.missed == ["C-01"] and claim.deferred == ["C-04"]


def test_probes_cover_every_clause(bm25):
    ranked = probe(bm25, 3)
    assert set(ranked) == set(CLAUSE_PROBES) == {"C-01", "C-02", "C-03", "C-04", "C-05"}


def _run(module, *args, env_extra=None):
    env = {**os.environ, "VERICLAIM_EMBEDDING_MODEL": "none", **(env_extra or {})}
    return subprocess.run([sys.executable, "-m", module, *args], cwd=REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=300)


def test_contract_cli(tmp_path):
    out = tmp_path / "report.json"
    proc = _run("vericlaim.contract", "--bm25-only", "--json", str(out))
    assert proc.returncode == 0, proc.stderr
    assert "citation recall (in scope): 100%" in proc.stdout and "deferred: C-04" in proc.stdout
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["retrieval_mode"] == "bm25" and report["citation_recall_in_scope"] == 1.0


def test_contract_cli_accepts_attachments_under_allowed_root(tmp_path):
    claim = json.loads(CLAIMS_FILE.read_text(encoding="utf-8"))[0]
    attachments = []
    for attachment in claim["attachments"]:
        source = CLAIMS_FILE.parent / attachment
        (tmp_path / source.name).write_bytes(source.read_bytes())
        attachments.append(source.name)
    claim["attachments"] = attachments
    claims = tmp_path / "claim.json"
    claims.write_text(json.dumps(claim), encoding="utf-8")
    out = tmp_path / "report.json"

    proc = _run("vericlaim.contract", str(claims), "--allowed-root", str(tmp_path), "--json", str(out))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    [result] = json.loads(out.read_text(encoding="utf-8"))["claims"]
    assert result["status"] == "completed" and result["found"] == result["applicable"] == ["C-01", "C-05"]


def test_pipeline_cli_contract_flag():
    proc = _run("vericlaim.pipeline", "data/synthetic-dataset/claims.json", "--extract-only", "--contract", "--no-save")
    assert proc.returncode == 0, proc.stderr
    lines = {line.split()[0]: line.split() for line in proc.stdout.splitlines() if line.startswith("CLM-")}
    assert [lines[c][3] for c in ("CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004")] == [
        "19", "15", "19", "18"]


# --- H. Real embedding model (skipped when bge-small is not in the local cache) --------------------

def _model_cached() -> bool:
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return False
    return isinstance(try_to_load_from_cache(DEFAULT_EMBEDDING_MODEL, "config.json"), str)


real_model = pytest.mark.skipif(not _model_cached(), reason="bge-small-en-v1.5 is not in the local model cache")


@pytest.fixture(scope="module")
def hybrid(index):
    retriever = build_retriever(index, DEFAULT_EMBEDDING_MODEL)
    if retriever.mode != "hybrid":
        pytest.skip(f"embedding model not usable: {retriever.dense_error}")
    return retriever


@real_model
def test_real_model_is_hybrid(hybrid):
    assert hybrid.embedder.name == DEFAULT_EMBEDDING_MODEL
    assert hybrid.embedder.encode_queries(["collision"]).shape == (1, 384)


@real_model
def test_real_hybrid_ranks_every_selected_clause_first(settings, hybrid):
    results = Orchestrator(settings=settings).process_file(CLAIMS_FILE)
    report = evaluate(results, ContractAnalyzer(retriever=hybrid), load_expected(EXPECTED_FILE))
    assert report.passed and report.retrieval_recall == 1.0 and report.mrr == 1.0


@real_model
def test_real_hybrid_understands_paraphrases_better_than_bm25(hybrid, bm25):
    def accuracy(retriever):
        return sum(hits[:1] == [cid] for cid, hits in probe(retriever, 3).items()) / len(CLAUSE_PROBES)

    assert accuracy(hybrid) >= 0.8 and accuracy(hybrid) > accuracy(bm25)
