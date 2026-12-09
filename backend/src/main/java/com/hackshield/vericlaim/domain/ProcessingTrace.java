package com.hackshield.vericlaim.domain;

import java.util.List;

/** End-to-end audit trail for one claim, including the measured cost and latency. */
public record ProcessingTrace(
        String claimId,
        List<TraceStep> steps,
        long totalDurationMs,
        boolean llmUsed,
        String damageAnalyzer,
        int schemaViolations,
        int regenerations,
        double estimatedCostEur) {

    public ProcessingTrace {
        steps = steps == null ? List.of() : List.copyOf(steps);
    }
}
