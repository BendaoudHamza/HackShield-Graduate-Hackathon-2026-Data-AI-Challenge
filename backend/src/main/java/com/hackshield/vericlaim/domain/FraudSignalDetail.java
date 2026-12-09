package com.hackshield.vericlaim.domain;

import java.util.List;

/**
 * The explainable unit behind the fraud score: which rule fired, how much it contributed, and
 * which evidence it relies on. Rendered to the judge-facing {@code fraud.signals} string array,
 * but kept structured for the review portal and the metrics.
 */
public record FraudSignalDetail(
        String signalId,
        String label,
        double weight,
        List<String> evidenceRefs,
        String rationale) {

    public FraudSignalDetail {
        evidenceRefs = evidenceRefs == null ? List.of() : List.copyOf(evidenceRefs);
    }

    /** Human-readable one-liner, used for the schema-compliant {@code signals} array. */
    public String toSignalString() {
        return "%s (poids %.2f) : %s".formatted(label, weight, rationale);
    }
}
