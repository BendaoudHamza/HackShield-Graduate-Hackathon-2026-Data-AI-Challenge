package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/**
 * Fraud block of the EvidenceStore. {@code score} and {@code signals} satisfy the mandatory
 * contract; {@code signalDetails}, {@code risk} and {@code assessable} are additive fields the
 * schema permits and the review portal needs.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record FraudAssessment(
        double score,
        List<String> signals,
        List<FraudSignalDetail> signalDetails,
        FraudRisk risk,
        boolean assessable,
        String assessabilityNote) {

    public FraudAssessment {
        if (score < 0.0 || score > 1.0) {
            throw new IllegalArgumentException("fraud score must be within [0,1] but was: " + score);
        }
        signals = signals == null ? List.of() : List.copyOf(signals);
        signalDetails = signalDetails == null ? List.of() : List.copyOf(signalDetails);
    }
}
