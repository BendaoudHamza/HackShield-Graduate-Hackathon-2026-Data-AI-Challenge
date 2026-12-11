"""Pure metric, edit-distance, latency, and citation-integrity helpers.

Zero external dependencies beyond the Python standard library and VeriClaim schemas.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Sequence
from typing import Any

from vericlaim.orchestration.pipeline import ClaimPipelineResult

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_whitespace(text: str) -> str:
    """Collapse consecutive whitespace to single spaces and strip edges."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def levenshtein_distance(reference: Sequence[str], hypothesis: Sequence[str]) -> int:
    """Compute exact Levenshtein edit distance (S + D + I) via dynamic programming."""
    ref_len = len(reference)
    hyp_len = len(hypothesis)
    if ref_len == 0:
        return hyp_len
    if hyp_len == 0:
        return ref_len

    prev = list(range(hyp_len + 1))
    curr = [0] * (hyp_len + 1)

    for i in range(1, ref_len + 1):
        curr[0] = i
        ref_item = reference[i - 1]
        for j in range(1, hyp_len + 1):
            cost = 0 if ref_item == hypothesis[j - 1] else 1
            curr[j] = min(
                prev[j] + 1,      # deletion
                curr[j - 1] + 1,  # insertion
                prev[j - 1] + cost,  # substitution or match
            )
        prev, curr = curr, prev

    return prev[hyp_len]


def compute_cer(reference: str, hypothesis: str, *, normalize: bool = True) -> dict[str, Any]:
    """Compute Character Error Rate: (S + D + I) / len(reference_chars)."""
    ref = normalize_whitespace(reference) if normalize else reference
    hyp = normalize_whitespace(hypothesis) if normalize else hypothesis
    ref_chars = list(ref)
    hyp_chars = list(hyp)
    if not ref_chars:
        return {
            "edit_distance": len(hyp_chars),
            "reference_length": 0,
            "hypothesis_length": len(hyp_chars),
            "cer": None,
            "whitespace_normalized": normalize,
        }
    edits = levenshtein_distance(ref_chars, hyp_chars)
    return {
        "edit_distance": edits,
        "reference_length": len(ref_chars),
        "hypothesis_length": len(hyp_chars),
        "cer": round(edits / len(ref_chars), 6),
        "whitespace_normalized": normalize,
    }


def compute_wer(reference: str, hypothesis: str) -> dict[str, Any]:
    """Compute Word Error Rate: (S + D + I) / len(reference_words)."""
    ref_words = normalize_whitespace(reference).split()
    hyp_words = normalize_whitespace(hypothesis).split()
    if not ref_words:
        return {
            "edit_distance": len(hyp_words),
            "reference_length": 0,
            "hypothesis_length": len(hyp_words),
            "wer": None,
        }
    edits = levenshtein_distance(ref_words, hyp_words)
    return {
        "edit_distance": edits,
        "reference_length": len(ref_words),
        "hypothesis_length": len(hyp_words),
        "wer": round(edits / len(ref_words), 6),
    }


def summarize_latencies_ms(samples_ms: Sequence[float]) -> dict[str, Any]:
    """Summarize repeated latency measurements with explicit sample size."""
    values = [float(x) for x in samples_ms]
    if not values:
        return {
            "sample_count": 0,
            "mean_ms": None,
            "median_ms": None,
            "min_ms": None,
            "max_ms": None,
            "stdev_ms": None,
            "p95_ms": None,
            "p95_note": "No latency samples collected.",
        }
    n = len(values)
    sorted_vals = sorted(values)
    # Only report p95 when sample size is at least 20; avoid misleading quantiles on tiny samples.
    p95_ms: float | None = None
    p95_note = (
        f"Not reported: sample_count={n} is below 20; p95 would not be statistically meaningful."
    )
    if n >= 20:
        idx = min(n - 1, max(0, int(0.95 * n + 0.999999) - 1))
        p95_ms = round(sorted_vals[idx], 3)
        p95_note = f"Empirical 95th percentile over {n} runs."

    return {
        "sample_count": n,
        "mean_ms": round(statistics.fmean(values), 3),
        "median_ms": round(statistics.median(values), 3),
        "min_ms": round(min(values), 3),
        "max_ms": round(max(values), 3),
        "stdev_ms": round(statistics.stdev(values), 3) if n >= 2 else 0.0,
        "p95_ms": p95_ms,
        "p95_note": p95_note,
    }


def audit_citation_integrity(result: ClaimPipelineResult) -> dict[str, Any]:
    """Audit evidence citations, clause citations, validation, coherence, and not_applicable isolation."""
    store_ev_ids = {ev.evidence_id for ev in result.evidence_store.evidences}
    raw_clauses = result.policy_package.clauses
    if isinstance(raw_clauses, dict):
        valid_clause_ids = {str(k) for k in raw_clauses.keys()}
    else:
        valid_clause_ids = {str(clause.clause_id) for clause in raw_clauses}

    fd = result.final_decision
    ev_citations = list(fd.evidence_ids)
    valid_ev = [eid for eid in ev_citations if eid in store_ev_ids]
    invalid_ev = [eid for eid in ev_citations if eid not in store_ev_ids]

    clause_citations = list(fd.all_clause_ids)
    valid_clauses = [cid for cid in clause_citations if cid in valid_clause_ids]
    invalid_clauses = [cid for cid in clause_citations if cid not in valid_clause_ids]

    validation_passed = (
        result.final_analysis.validation_passed
        if result.final_analysis is not None
        else True
    )
    coherence_passed = bool(fd.coherence_passed)
    coherence_checks_total = len(fd.coherence_checks)
    coherence_checks_failed = sum(1 for c in fd.coherence_checks if not c.passed)

    not_applicable_ids: list[str] = []
    not_applicable_in_contradictions: list[str] = []
    if result.final_analysis is not None:
        analysis = result.final_analysis.analysis
        for rel in analysis.relevance:
            if rel.status == "not_applicable":
                not_applicable_ids.append(rel.evidence_id)
        na_set = set(not_applicable_ids)
        for finding in analysis.findings:
            if finding.outcome == "inconsistent":
                for eid in finding.evidence_ids:
                    if eid in na_set:
                        not_applicable_in_contradictions.append(eid)

    na_set = set(not_applicable_ids)
    not_applicable_in_fraud_signals: list[str] = []
    for sig in result.fraud_assessment.signals:
        for eid in sig.evidence_ids:
            if eid in na_set:
                not_applicable_in_fraud_signals.append(eid)

    return {
        "claim_id": result.claim_id,
        "evidence_store_size": len(store_ev_ids),
        "policy_clauses_available": sorted(valid_clause_ids),
        "evidence_citations_total": len(ev_citations),
        "evidence_citations_valid": len(valid_ev),
        "evidence_citations_invalid": len(invalid_ev),
        "invalid_evidence_ids": invalid_ev,
        "clause_citations_total": len(clause_citations),
        "clause_citations_valid": len(valid_clauses),
        "clause_citations_invalid": len(invalid_clauses),
        "invalid_clause_ids": invalid_clauses,
        "validation_passed": validation_passed,
        "validation_failure_count": 0 if validation_passed else 1,
        "coherence_passed": coherence_passed,
        "coherence_failure_count": 0 if coherence_passed else 1,
        "coherence_checks_total": coherence_checks_total,
        "coherence_checks_failed": coherence_checks_failed,
        "not_applicable_evidence_ids": sorted(set(not_applicable_ids)),
        "not_applicable_in_contradictions": sorted(set(not_applicable_in_contradictions)),
        "not_applicable_in_fraud_signals": sorted(set(not_applicable_in_fraud_signals)),
        "not_applicable_isolation_passed": (
            len(not_applicable_in_contradictions) == 0
            and len(not_applicable_in_fraud_signals) == 0
        ),
    }
