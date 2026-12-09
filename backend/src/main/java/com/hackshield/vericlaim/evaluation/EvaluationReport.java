package com.hackshield.vericlaim.evaluation;

import com.hackshield.vericlaim.metrics.MetricsSnapshot;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;

/** The complete experimental result, written to results/evaluation-report.json. */
public record EvaluationReport(
        OffsetDateTime runAt,
        String configuration,
        int caseCount,
        double decisionAccuracy,
        double routeAccuracy,
        double fraudRiskAccuracy,
        double fullyCorrectRate,
        double requiredCitationCoverage,
        double citationResolutionRate,
        long decisionsWithoutValidCitation,
        double humanReviewRate,
        double automaticRate,
        Map<String, Long> routeDistribution,
        Map<String, Long> decisionDistribution,
        ConfusionMatrix fraudConfusionMatrix,
        double fraudPrecision,
        double fraudRecall,
        double fraudF1,
        Map<String, Double> fraudScoreByCase,
        double avgLatencyMs,
        double p95LatencyMs,
        double estimatedCostPerClaimEur,
        List<CaseOutcome> cases,
        List<String> falsePositives,
        List<String> falseNegatives,
        MetricsSnapshot operationalMetrics) {
}
