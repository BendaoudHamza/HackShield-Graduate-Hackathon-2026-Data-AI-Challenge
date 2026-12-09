package com.hackshield.vericlaim.metrics;

import java.util.Map;

/** Point-in-time operational view, shaped on the metric list in RESULTS_EXPECTATIONS.md. */
public record MetricsSnapshot(
        long claimsProcessed,
        double avgLatencyMs,
        double p50LatencyMs,
        double p95LatencyMs,
        long maxLatencyMs,
        Map<String, Long> decisions,
        Map<String, Long> routes,
        double humanReviewRate,
        double automaticRate,
        Map<String, Long> agentInvocations,
        Map<String, Long> agentFailures,
        Map<String, Double> agentFailureRate,
        long schemaViolations,
        long regenerations,
        long citationsChecked,
        long citationsUnresolved,
        long citationsUnsupported,
        double citationValidityRate,
        double citationSupportRate,
        long decisionsWithoutValidCitation,
        double estimatedCostEur,
        double estimatedCostPerClaimEur,
        String damageAnalyzer,
        boolean llmEnabled) {
}
