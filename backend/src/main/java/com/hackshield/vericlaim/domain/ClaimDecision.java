package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/**
 * Output contract, shaped on the example in RESULTS_EXPECTATIONS.md and extended with the trace,
 * the clause findings and the error states the architecture document requires.
 *
 * <p>Every entry of {@code citations} is guaranteed by
 * {@link com.hackshield.vericlaim.evidence.CitationValidator} to resolve either to an
 * {@code evidence_id} present in the EvidenceStore or to a clause id present in the contract.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record ClaimDecision(
        String claimId,
        CoverageDecision decision,
        Route route,
        double fraudScore,
        FraudRisk fraudRisk,
        List<String> fraudSignals,
        Integer eligibleAmountEur,
        Integer deductibleAppliedEur,
        List<String> citations,
        double confidence,
        boolean needsHumanReview,
        String explanation,
        List<String> errorStates,
        List<ClauseFinding> clauseFindings,
        String letterDraft,
        ProcessingTrace trace) {

    public ClaimDecision {
        fraudSignals = fraudSignals == null ? List.of() : List.copyOf(fraudSignals);
        citations = citations == null ? List.of() : List.copyOf(citations);
        errorStates = errorStates == null ? List.of() : List.copyOf(errorStates);
        clauseFindings = clauseFindings == null ? List.of() : List.copyOf(clauseFindings);
        if (confidence < 0.0 || confidence > 1.0) {
            throw new IllegalArgumentException("confidence must be within [0,1] but was: " + confidence);
        }
    }

    public ClaimDecision withTrace(ProcessingTrace newTrace) {
        return new ClaimDecision(claimId, decision, route, fraudScore, fraudRisk, fraudSignals,
                eligibleAmountEur, deductibleAppliedEur, citations, confidence, needsHumanReview,
                explanation, errorStates, clauseFindings, letterDraft, newTrace);
    }

    public ClaimDecision withLetter(String letter) {
        return new ClaimDecision(claimId, decision, route, fraudScore, fraudRisk, fraudSignals,
                eligibleAmountEur, deductibleAppliedEur, citations, confidence, needsHumanReview,
                explanation, errorStates, clauseFindings, letter, trace);
    }
}
