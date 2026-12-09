package com.hackshield.vericlaim.domain;

import java.util.List;

/**
 * A retrieved clause together with why the reasoner considers it applicable and which evidence
 * triggered it. This is the traceability record behind every clause citation.
 */
public record ClauseFinding(
        String clauseId,
        String title,
        double retrievalScore,
        boolean applicable,
        String reason,
        List<String> supportingEvidence,
        String snippet) {

    public ClauseFinding {
        supportingEvidence = supportingEvidence == null ? List.of() : List.copyOf(supportingEvidence);
    }
}
